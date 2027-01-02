import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .bank_sync import bank_problems, stale_connections, sync_in_background
from .db import get_db
from .dependencies import bearer, current_user
from .encryption import lookup_digest
from .models import Account, Budget, Goal, Loan, RecurringBill, Transaction, Transfer, User, WidgetKey
from .schemas import EXPENSE_CATEGORIES, WidgetKeyCreate, WidgetKeyCreated, WidgetKeyResponse, WidgetSummary


KEY_PREFIX = "mfw_"
MAX_KEYS = 10
LIST_LIMIT = 12
TREND_DAYS = 30

router = APIRouter()


def widget_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    """Accept a widget key only. Sign-in tokens don't work here, and widget keys don't work anywhere else."""
    token = credentials.credentials if credentials else ""
    key = db.scalar(select(WidgetKey).where(WidgetKey.key_digest == lookup_digest(token))) if token.startswith(KEY_PREFIX) else None
    if not key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="This widget key is not valid or was cancelled")
    today = datetime.now(timezone.utc).date()
    if key.last_used_on != today:
        key.last_used_on = today
        db.commit()
    return db.get_one(User, key.user_id)


@router.get("/api/widget-keys", response_model=list[WidgetKeyResponse])
def list_widget_keys(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[WidgetKey]:
    return list(db.scalars(select(WidgetKey).where(WidgetKey.user_id == user.id).order_by(WidgetKey.id)).all())


@router.post("/api/widget-keys", response_model=WidgetKeyCreated, status_code=status.HTTP_201_CREATED)
def create_widget_key(payload: WidgetKeyCreate, user: User = Depends(current_user), db: Session = Depends(get_db)) -> WidgetKeyCreated:
    if db.scalar(select(func.count()).select_from(WidgetKey).where(WidgetKey.user_id == user.id)) >= MAX_KEYS:
        raise HTTPException(status_code=409, detail="Cancel a widget key you no longer use before adding another")
    # Hex, because lookup_digest ignores letter case. Only the digest is stored, so the key can be shown just this once.
    token = KEY_PREFIX + secrets.token_hex(32)
    key = WidgetKey(user_id=user.id, name=payload.name, key_digest=lookup_digest(token))
    db.add(key)
    db.commit()
    db.refresh(key)
    return WidgetKeyCreated(id=key.id, name=key.name, created_at=key.created_at, last_used_on=key.last_used_on, key=token)


@router.delete("/api/widget-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_widget_key(key_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    key = db.scalar(select(WidgetKey).where(WidgetKey.id == key_id, WidgetKey.user_id == user.id))
    if not key:
        raise HTTPException(status_code=404, detail="Widget key not found")
    db.delete(key)
    db.commit()


@router.get("/api/widget/summary", response_model=WidgetSummary)
def widget_summary(today: date, background: BackgroundTasks, user: User = Depends(widget_user), db: Session = Depends(get_db)) -> dict[str, object]:
    """Everything the widgets show, for the month of `today`, which is the device's own date."""
    for connection_id in stale_connections(db, user.id):
        background.add_task(sync_in_background, connection_id)
    accounts = db.scalars(select(Account).where(Account.user_id == user.id).order_by(Account.id)).all()
    transactions = db.scalars(select(Transaction).where(Transaction.user_id == user.id)).all()
    transfers = db.scalars(select(Transfer).where(Transfer.user_id == user.id)).all()
    bills = db.scalars(select(RecurringBill).where(RecurringBill.user_id == user.id, RecurringBill.is_archived.is_(False))).all()
    budgets = db.scalars(select(Budget).where(Budget.user_id == user.id).order_by(Budget.id)).all()

    balances = {account.id: account.opening_balance for account in accounts}
    for item in transactions:
        balances[item.account_id] += item.amount if item.transaction_type == "income" else -item.amount
    for item in transfers:
        balances[item.from_account_id] -= item.amount
        balances[item.to_account_id] += item.amount
    active = [{"name": account.name, "balance": balances[account.id]} for account in accounts if not account.is_archived]

    zero = Decimal("0.00")
    balance = sum((account["balance"] for account in active), zero)

    # Closing balance of each day, worked back from today's. Anything dated ahead is already in the balance, so it counts as today.
    shown = {account.id for account in accounts if not account.is_archived}
    changes: dict[date, Decimal] = {}
    for item in transactions:
        if item.account_id in shown:
            day = min(item.occurred_on, today)
            changes[day] = changes.get(day, zero) + (item.amount if item.transaction_type == "income" else -item.amount)
    for item in transfers:
        day = min(item.occurred_on, today)
        changes[day] = changes.get(day, zero) + item.amount * ((item.to_account_id in shown) - (item.from_account_id in shown))
    trend = [balance]
    for days in range(TREND_DAYS - 1):
        trend.append(trend[-1] - changes.get(today - timedelta(days=days), zero))

    income = zero
    categories: dict[str, Decimal] = {}
    for item in transactions:
        if (item.occurred_on.year, item.occurred_on.month) != (today.year, today.month):
            continue
        if item.transaction_type == "income":
            income += item.amount
        else:
            categories[item.category] = categories.get(item.category, zero) + item.amount
    spending = sum(categories.values(), zero)

    # Budget names are typed by hand. None tells the widget that the name fits no expense category, so spending can't be counted.
    spent = {name.casefold(): zero for name in EXPENSE_CATEGORIES} | {name.casefold(): amount for name, amount in categories.items()}
    names = {account.id: account.name for account in accounts}
    recent = [{"name": item.name, "category": item.category, "type": item.transaction_type, "amount": item.amount, "date": item.occurred_on, "id": item.id} for item in transactions]
    recent += [{"name": f"Transfer to {names[item.to_account_id]}", "category": "Transfer", "type": "transfer", "amount": item.amount, "date": item.occurred_on, "id": item.id} for item in transfers]
    return {
        "balance": balance,
        "trend": trend[::-1],
        "accounts": active,
        "income": income,
        "spending": spending,
        "margin": income - spending,
        "savings_rate": max(0, int(((income - spending) / income * 100).quantize(Decimal(1), ROUND_HALF_UP))) if income else 0,
        "categories": [{"name": name, "amount": amount} for name, amount in sorted(categories.items(), key=lambda item: (-item[1], item[0]))],
        "budgets": [{"category": item.category, "limit": item.monthly_limit, "spent": spent.get(item.category.strip().casefold())} for item in budgets],
        "bills": sorted(bills, key=lambda item: (item.next_due, item.id))[:LIST_LIMIT],
        "recent": sorted(recent, key=lambda item: (item["date"], item["id"]), reverse=True)[:LIST_LIMIT],
        "goals": db.scalars(select(Goal).where(Goal.user_id == user.id).order_by(Goal.id)).all(),
        "loans": db.scalars(select(Loan).where(Loan.user_id == user.id).order_by(Loan.id)).all(),
        "bank_problems": bank_problems(db, user.id),
    }
