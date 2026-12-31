import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import plaid
from .bank_refresh import live_calls_this_month, refresh_banks, refresh_state
from .bank_sync import catch_up, claim_overdue_connections, lock_user, save_accounts, stale_connections, sync_connection, sync_in_background, utc
from .config import settings
from .db import SessionLocal, get_db
from .dependencies import current_user
from .encryption import lookup_digest
from .models import Account, BankAccount, BankConnection, User
from .schemas import BankAccountChoices, BankLinkCreate, BankLinkResponse, BankStateResponse


HISTORY_DAYS = 90
router = APIRouter(prefix="/api/bank")


def is_allowed(user: User) -> bool:
    return settings.bank_link_ready and user.email.lower() in settings.bank_link_allowed


def bank_user(user: User = Depends(current_user)) -> User:
    """Each linked bank uses up the owner's Plaid plan, so only the emails they chose can link one."""
    if not is_allowed(user):
        raise HTTPException(status_code=403, detail="Bank linking is not turned on for this account")
    return user


def is_test(connection: BankConnection) -> bool:
    return (connection.access_token or "").startswith("access-sandbox-")


def own_connection(db: Session, user: User, connection_id: int) -> BankConnection:
    connection = db.scalar(select(BankConnection).where(BankConnection.id == connection_id, BankConnection.user_id == user.id, BankConnection.status != "linking"))
    if not connection:
        raise HTTPException(status_code=404, detail="Bank connection not found")
    return connection


def bank_state(db: Session, user: User, message: str | None = None) -> dict[str, Any]:
    connections = db.scalars(select(BankConnection).where(BankConnection.user_id == user.id).order_by(BankConnection.id)).all()
    accounts = db.scalars(select(BankAccount).join(BankConnection).where(BankConnection.user_id == user.id).order_by(BankAccount.id)).all()
    return {
        "available": True,
        "test_mode": settings.plaid_env == "sandbox",
        "waiting": any(item.link_token for item in connections),
        "message": message,
        "live_calls_this_month": live_calls_this_month(db, user.id),
        "connections": [
            {"id": item.id, "institution": item.institution or "Your bank", "status": item.status, "synced_at": item.synced_at, **refresh_state(item), "accounts": [account for account in accounts if account.connection_id == item.id]}
            for item in connections if item.status != "linking"
        ],
    }


def unreachable(error: plaid.PlaidError) -> HTTPException:
    return HTTPException(status_code=502, detail=f"The bank service did not accept the request ({error.code}). Try again in a few minutes.")


def remove_at_plaid(connection: BankConnection) -> None:
    try:
        plaid.call("/item/remove", access_token=connection.access_token)
    except plaid.PlaidError as error:
        # These mean that Plaid no longer has the connection, or that it belongs to the other environment.
        if error.code not in {"ITEM_NOT_FOUND", "INVALID_ACCESS_TOKEN"}:
            raise unreachable(error) from error


def is_dead_link(connection: BankConnection) -> bool:
    """True for a sign-in left over from the other Plaid environment, or a first sign-in never finished within a day."""
    environment = (connection.link_token or "").split("-")[1:2]
    if environment and environment[0] in plaid.HOSTS and environment[0] != settings.plaid_env:
        return True
    return connection.status == "linking" and utc(connection.created_at) < datetime.now(timezone.utc) - timedelta(days=1)


def collect_finished_links(db: Session, user: User) -> str | None:
    """Pick up banks the user signed in to on Plaid's page. Returns a message if one could not be added."""
    lock_user(db, user.id)
    message = None
    for connection in db.scalars(select(BankConnection).where(BankConnection.user_id == user.id, BankConnection.link_token.is_not(None))).all():
        if is_dead_link(connection):
            connection.link_token = None
            if connection.status == "linking":
                db.delete(connection)
            continue
        try:
            sessions = plaid.call("/link/token/get", link_token=connection.link_token).get("link_sessions") or []
        except plaid.PlaidError as error:
            if error.code != "INVALID_LINK_TOKEN":
                raise unreachable(error) from error
            sessions = []
            connection.link_token = None
        if connection.access_token:
            if any(session.get("finished_at") for session in sessions):
                connection.link_token = None
            continue
        added = [item for session in sessions for item in (session.get("results") or {}).get("item_add_results") or []]
        if not added:
            if not connection.link_token:
                db.delete(connection)
            continue
        try:
            result = plaid.call("/item/public_token/exchange", public_token=added[0]["public_token"])
        except plaid.PlaidError as error:
            raise unreachable(error) from error
        institution = added[0].get("institution") or {}
        connection.access_token = result["access_token"]
        connection.item_lookup = lookup_digest(result["item_id"])
        connection.institution = institution.get("name")
        connection.institution_lookup = lookup_digest(institution["institution_id"]) if institution.get("institution_id") else None
        connection.link_token = None
        connection.status = "choose"
        db.commit()  # The access token can't be fetched twice, so keep it before anything else can fail.
        lock_user(db, user.id)
    db.flush()

    # A commit above may have let another request in, so read the current rows again.
    for connection in db.scalars(select(BankConnection).where(BankConnection.user_id == user.id, BankConnection.status == "choose").execution_options(populate_existing=True)).all():
        try:
            save_accounts(db, connection, plaid.call("/accounts/get", access_token=connection.access_token)["accounts"], datetime.now(timezone.utc))
        except plaid.PlaidError as error:
            raise unreachable(error) from error
        db.flush()
        mine = {(item.name, item.mask) for item in db.scalars(select(BankAccount).where(BankAccount.connection_id == connection.id))}
        others = db.scalars(select(BankAccount).join(BankConnection).where(BankConnection.user_id == user.id, BankConnection.id != connection.id, BankConnection.institution_lookup == connection.institution_lookup)).all()
        if any((item.name, item.mask) in mine for item in others):
            remove_at_plaid(connection)
            db.execute(delete(BankConnection).where(BankConnection.id == connection.id))
            message = "That bank is already linked."
    db.commit()
    return message


@router.get("", response_model=BankStateResponse)
def read_bank(background: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    if not is_allowed(user):
        return {"available": False}
    for connection_id in stale_connections(db, user.id):
        background.add_task(sync_in_background, connection_id)
    return bank_state(db, user)


@router.post("/link", response_model=BankLinkResponse)
def start_link(payload: BankLinkCreate, user: User = Depends(bank_user), db: Session = Depends(get_db)) -> dict[str, str]:
    """Start signing in on Plaid's own page. With a connection id, sign in again to a bank that is already linked."""
    collect_finished_links(db, user)
    existing = own_connection(db, user, payload.connection_id) if payload.connection_id else None
    request: dict[str, Any] = {
        "client_name": "MoneyFlow",
        "language": "en",
        "country_codes": ["US"],
        "user": {"client_user_id": str(user.id)},
        "hosted_link": {"completion_redirect_uri": f"{settings.app_url}?bank=done"},
    }
    if settings.render_external_url:
        request["webhook"] = f"{settings.render_external_url}/api/bank/webhook"
    if existing:
        request["access_token"] = existing.access_token
    else:
        request |= {"products": ["transactions"], "transactions": {"days_requested": HISTORY_DAYS}}
    try:
        created = plaid.call("/link/token/create", **request)
    except plaid.PlaidError as error:
        raise unreachable(error) from error
    connection = existing or BankConnection(user_id=user.id, status="linking")
    connection.link_token = created["link_token"]
    db.add(connection)
    db.commit()
    return {"url": created["hosted_link_url"]}


@router.post("/finish", response_model=BankStateResponse)
def finish_link(user: User = Depends(bank_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    message = collect_finished_links(db, user)
    for connection in db.scalars(select(BankConnection).where(BankConnection.user_id == user.id, BankConnection.status == "login_required")).all():
        sync_connection(db, connection)
    return bank_state(db, user, message)


@router.put("/connections/{connection_id}/accounts", response_model=BankStateResponse)
def choose_accounts(connection_id: int, payload: BankAccountChoices, user: User = Depends(bank_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Decide where each bank account goes, then import. An account that is already linked can't be moved."""
    lock_user(db, user.id)
    connection = own_connection(db, user, connection_id)
    accounts = {item.id: item for item in db.scalars(select(BankAccount).where(BankAccount.connection_id == connection.id))}
    taken = set(db.scalars(select(BankAccount.account_id).where(BankAccount.account_id.is_not(None))))
    for choice in payload.choices:
        bank_account = accounts.get(choice.id)
        if not bank_account or bank_account.account_id:
            raise HTTPException(status_code=409, detail="That bank account is already linked or no longer exists")
        if choice.action == "skip":
            continue
        if choice.action == "new":
            name = f"{bank_account.name} {bank_account.mask}" if bank_account.mask else bank_account.name
            account = Account(user_id=user.id, name=(f"Test {name}" if is_test(connection) else name)[:120], account_type=bank_account.account_type, currency=bank_account.currency[:3])
            db.add(account)
            db.flush()
        else:
            if is_test(connection):
                raise HTTPException(status_code=422, detail="Test banks can only use new accounts, so fake data never mixes with yours")
            account = db.scalar(select(Account).where(Account.id == choice.account_id, Account.user_id == user.id, Account.is_archived.is_(False)))
            if not account:
                raise HTTPException(status_code=404, detail="Account not found")
            if account.id in taken:
                raise HTTPException(status_code=409, detail=f"{account.name} is already linked to a bank account")
        taken.add(account.id)
        bank_account.account_id = account.id
    connection.status = "active"
    connection.cursor = None  # Read the history again for the accounts that were just added.
    db.commit()
    sync_connection(db, connection)
    return bank_state(db, user)


@router.post("/sync", response_model=BankStateResponse)
def sync_now(user: User = Depends(bank_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    for connection in db.scalars(select(BankConnection).where(BankConnection.user_id == user.id)).all():
        sync_connection(db, connection)
    return bank_state(db, user)


@router.post("/refresh", response_model=BankStateResponse)
def refresh_balances(user: User = Depends(bank_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Ask every bank for its balance right now. Plaid bills each call, so a bank in its cooldown is left out."""
    refresh_banks(db, user.id)
    db.expire_all()
    return bank_state(db, user)


@router.delete("/connections/{connection_id}", response_model=BankStateResponse)
def disconnect(connection_id: int, user: User = Depends(bank_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Stop the bank's access. Accounts and transactions stay, except those of a test bank."""
    lock_user(db, user.id)
    connection = own_connection(db, user, connection_id)
    remove_at_plaid(connection)
    if is_test(connection):
        fake = select(BankAccount.account_id).where(BankAccount.connection_id == connection.id, BankAccount.account_id.is_not(None))
        db.execute(delete(Account).where(Account.id.in_(list(db.scalars(fake))), Account.user_id == user.id))
    db.execute(delete(BankConnection).where(BankConnection.id == connection.id))
    db.commit()
    return bank_state(db, user)


def connection_for_webhook(body: bytes, signature: str) -> int | None:
    if not settings.bank_link_ready or not plaid.is_genuine_webhook(body, signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")
    item_id = json.loads(body).get("item_id")
    with SessionLocal() as db:
        return db.scalar(select(BankConnection.id).where(BankConnection.item_lookup == lookup_digest(item_id))) if item_id else None


@router.post("/webhook")
async def webhook(request: Request, background: BackgroundTasks, plaid_verification: str = Header(default="")) -> dict[str, str]:
    """Plaid calls this when a bank has something new. The update itself is always fetched from Plaid."""
    connection_id = await run_in_threadpool(connection_for_webhook, await request.body(), plaid_verification)
    if connection_id:
        background.add_task(sync_in_background, connection_id)
    return {"status": "ok"}


@router.post("/catch-up")
def start_catch_up(background: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, str]:
    """Supabase calls this daily, in case Plaid's messages were missed. It needs no sign-in: it returns nothing private and only starts updates that are overdue."""
    if settings.bank_link_ready:
        background.add_task(catch_up, claim_overdue_connections(db))
    return {"status": "ok"}
