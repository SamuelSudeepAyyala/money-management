import time
from ipaddress import IPv6Address, ip_address, ip_network

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .encryption import lookup_digest
from .models import LoginAttempt


MAX_ATTEMPTS = 5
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


def start_login_attempt(db: Session, email: str, address: str) -> str:
    """Record an attempt before the password is checked, so parallel guesses can't all slip under the limit."""
    now = int(time.time())
    key = lookup_digest(f"{email.strip().lower()}|{address}")
    db.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at <= now - WINDOW_SECONDS))
    attempt = LoginAttempt(attempt_key=key, attempted_at=now)
    db.add(attempt)
    db.commit()
    count, oldest = db.execute(select(func.count(), func.min(LoginAttempt.attempted_at)).where(LoginAttempt.attempt_key == key)).one()
    if count > MAX_ATTEMPTS:
        # Blocked tries aren't kept, so retrying early doesn't extend the wait.
        db.delete(attempt)
        db.commit()
        wait = max(1, oldest + WINDOW_SECONDS - now)
        minutes = -(-wait // 60)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=f"Too many sign-in attempts. Try again in {minutes} minute{'' if minutes == 1 else 's'}.", headers={"Retry-After": str(wait)})
    return key


def clear_login_attempts(db: Session, key: str) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.attempt_key == key))
    db.commit()
