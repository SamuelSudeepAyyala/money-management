import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from . import plaid
from .bank_sync import lock_user, match_balances, save_accounts, sync_connection, utc
from .db import SessionLocal
from .models import BankBalanceCall, BankConnection


COOLDOWN = timedelta(minutes=5)
RETRY_AFTER = timedelta(minutes=1)
PLAID_TIMEOUT = 45
# A refresh cut off by a server restart stops showing as running after this long.
GIVE_UP_AFTER = timedelta(seconds=90)
SHOW_ERROR_FOR = timedelta(hours=1)
OLDEST_BALANCE = timedelta(hours=24)
MAX_PARALLEL = 5
NOT_ON_PLAN = {"PRODUCT_NOT_ENABLED", "PRODUCTS_NOT_SUPPORTED", "INVALID_PRODUCT", "UNAUTHORIZED_ROUTE_ACCESS"}
logger = logging.getLogger(__name__)


def claim_banks(db: Session, user_id: int) -> list[int]:
    """Start the cooldown of every bank that may be refreshed now. Only one of several simultaneous requests gets each bank."""
    now = datetime.now(timezone.utc)
    claimed = db.scalars(
        update(BankConnection)
        .where(
            BankConnection.user_id == user_id,
            BankConnection.status.in_(["active", "error"]),
            BankConnection.access_token.is_not(None),
            or_(BankConnection.refresh_available_at.is_(None), BankConnection.refresh_available_at <= now),
        )
        .values(refresh_started_at=now, refresh_available_at=now + COOLDOWN, refresh_error=None)
        .returning(BankConnection.id)
        .execution_options(synchronize_session=False)
    ).all()
    db.commit()
    return sorted(claimed)


def refresh_banks(db: Session, user_id: int) -> None:
    claimed = claim_banks(db, user_id)
    if claimed:
        with ThreadPoolExecutor(min(len(claimed), MAX_PARALLEL)) as pool:
            list(pool.map(refresh_safely, claimed))


def refresh_safely(connection_id: int) -> None:
    """One bank must not stop the rest."""
    try:
        with SessionLocal() as db:
            refresh_bank(db, connection_id)
    except Exception as error:  # The message could hold bank data, so log only its type.
        logger.error("Balance refresh failed: %s", type(error).__name__)
        with SessionLocal() as db:
            finish(db, connection_id, "UNKNOWN")


def finish(db: Session, connection_id: int, code: str | None) -> None:
    values = {"refresh_started_at": None, "refresh_error": code}
    if code:
        values["refresh_available_at"] = datetime.now(timezone.utc) + RETRY_AFTER
    if code == "ITEM_LOGIN_REQUIRED":
        values["status"] = "login_required"
    db.execute(update(BankConnection).where(BankConnection.id == connection_id).values(**values).execution_options(synchronize_session=False))
    db.commit()


def refresh_bank(db: Session, connection_id: int) -> None:
    connection = db.get(BankConnection, connection_id)
    if not connection:
        return
    user_id, token = connection.user_id, connection.access_token
    db.commit()  # Hold no database connection while waiting for the bank.
    now = datetime.now(timezone.utc)
    answer, code = None, None
    try:
        # Apple Card and some Capital One links need the oldest balance we accept. Other banks ignore it.
        answer = plaid.call("/accounts/balance/get", timeout=PLAID_TIMEOUT, access_token=token, options={"min_last_updated_datetime": (now - OLDEST_BALANCE).isoformat(timespec="seconds")})
    except plaid.PlaidError as error:
        code = error.code[:64]
        logger.warning("Balance refresh failed: %s", code)

    # Plaid bills successful calls. After a timeout we can't know, so it counts too. Recorded first, so nothing below can lose it.
    outcome = "success" if answer is not None else "unknown" if code == "UNREACHABLE" else "failed"
    lock_user(db, user_id)
    current = db.scalar(select(BankConnection).where(BankConnection.id == connection_id).execution_options(populate_existing=True))
    db.add(BankBalanceCall(user_id=user_id, connection_id=connection_id if current else None, called_at=now, outcome=outcome))
    db.commit()
    if not current:
        return  # Disconnected in the meantime.

    if answer is not None:
        lock_user(db, user_id)
        save_accounts(db, current, answer["accounts"], datetime.now(timezone.utc))
        db.flush()
        match_balances(db, current)
        db.commit()
    finish(db, connection_id, code)
    if answer is not None or code in NOT_ON_PLAN:
        db.expire_all()
        fresh = db.get(BankConnection, connection_id)
        if fresh:
            sync_connection(db, fresh)


def refresh_state(connection: BankConnection) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    started = connection.refresh_started_at
    available = utc(connection.refresh_available_at) if connection.refresh_available_at else None
    recent = available is not None and available > now - SHOW_ERROR_FOR
    return {
        "refreshing": bool(started and utc(started) > now - GIVE_UP_AFTER),
        "refresh_available_at": available if available and available > now else None,
        "refresh_error": explain(connection.refresh_error) if recent else None,
    }


def explain(code: str | None) -> str | None:
    if not code or code == "ITEM_LOGIN_REQUIRED":  # The sign-in warning already covers that one.
        return None
    if code in NOT_ON_PLAN:
        return "Live balances are not available for this bank on your Plaid plan. Transactions still update."
    if code == "UNREACHABLE":
        return "The bank did not answer in time. The saved balance has not changed."
    return "The bank could not be refreshed. The saved balance has not changed."


def live_calls_this_month(db: Session, user_id: int) -> int:
    """Calls that Plaid billed or may have billed since the month began (UTC)."""
    start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count()).select_from(BankBalanceCall).where(BankBalanceCall.user_id == user_id, BankBalanceCall.called_at >= start, BankBalanceCall.outcome != "failed")) or 0
