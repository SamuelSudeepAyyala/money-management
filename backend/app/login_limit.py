import time
from ipaddress import IPv6Address, ip_address, ip_network

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .encryption import lookup_digest
from .models import LoginAttempt


MAX_ATTEMPTS = 5
MAX_ACCOUNT_ATTEMPTS = 20
WINDOW_SECONDS = 15 * 60


def client_address(request: Request) -> str:
    # Render serves the API through Cloudflare, which overwrites this header, so callers can't choose its value.
    raw = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")
    try:
        address = ip_address(raw)
    except ValueError:
        return raw
    # One IPv6 customer usually controls a whole /64, so treat it as one address.
    return str(ip_network((address, 64), strict=False)) if isinstance(address, IPv6Address) else str(address)


def start_login_attempt(db: Session, email: str, address: str) -> list[LoginAttempt]:
    """Record an attempt before the password is checked, so parallel guesses can't all slip under the limits."""
    now = int(time.time())
    account = email.strip().lower()
    db.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at <= now - WINDOW_SECONDS))
    # One row counts tries from this address, the other counts tries on the account from every address.
    by_address = LoginAttempt(attempt_key=lookup_digest(f"{account}|{address}"), attempted_at=now)
    by_account = LoginAttempt(attempt_key=lookup_digest(f"login-account|{account}"), attempted_at=now)
    db.add_all([by_address, by_account])
    db.commit()
    waits = [_wait_seconds(db, by_address.attempt_key, MAX_ATTEMPTS, now), _wait_seconds(db, by_account.attempt_key, MAX_ACCOUNT_ATTEMPTS, now)]
    wait = max(waits)
    if wait:
        # Blocked tries aren't kept, so retrying early doesn't extend the wait and one address can't use up the account's limit.
        _delete_attempts(db, [by_address, by_account])
        minutes = -(-wait // 60)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=f"Too many sign-in attempts. Try again in {minutes} minute{'' if minutes == 1 else 's'}.", headers={"Retry-After": str(wait)})
    return [by_address, by_account]


def finish_login(db: Session, attempts: list[LoginAttempt]) -> None:
    """Forget this address's tries. Failed tries from other addresses still count against the account."""
    by_address, by_account = attempts
    db.execute(delete(LoginAttempt).where(LoginAttempt.attempt_key == by_address.attempt_key))
    _delete_attempts(db, [by_account])


def _wait_seconds(db: Session, key: str, limit: int, now: int) -> int:
    count, oldest = db.execute(select(func.count(), func.min(LoginAttempt.attempted_at)).where(LoginAttempt.attempt_key == key)).one()
    return max(1, oldest + WINDOW_SECONDS - now) if count > limit else 0


def _delete_attempts(db: Session, attempts: list[LoginAttempt]) -> None:
    # Deleting by id tolerates a row that a parallel sign-in has already removed.
    db.execute(delete(LoginAttempt).where(LoginAttempt.id.in_([attempt.id for attempt in attempts])))
    db.commit()
