import hashlib
import hmac
import time
from decimal import Decimal
from typing import Any

import httpx
import jwt

from .config import settings


HOSTS = {"sandbox": "https://sandbox.plaid.com", "production": "https://production.plaid.com"}
WEBHOOK_MAX_AGE = 300
_webhook_keys: dict[str, dict[str, Any]] = {}


class PlaidError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def call(path: str, timeout: float = 30, **body: Any) -> dict[str, Any]:
    """Send one request to Plaid. Errors carry only Plaid's code, never the tokens that were sent."""
    try:
        response = httpx.post(
            HOSTS[settings.plaid_env] + path,
            json=body,
            headers={"PLAID-CLIENT-ID": settings.plaid_client_id, "PLAID-SECRET": settings.plaid_secret, "Plaid-Version": "2020-09-14"},
            timeout=timeout,
        )
        # Decimal keeps amounts exact.
        data = response.json(parse_float=Decimal)
    except (httpx.HTTPError, ValueError):
        raise PlaidError("UNREACHABLE") from None
    if response.status_code != 200:
        raise PlaidError(str(data.get("error_code") or "UNKNOWN"))
    return data


def transaction_updates(access_token: str, cursor: str | None) -> tuple[list[dict[str, Any]], list[str], str]:
    """Return every new or changed transaction, the ids that were removed, and the next cursor."""
    for _ in range(3):
        changed: list[dict[str, Any]] = []
        removed: list[str] = []
        position = cursor or ""
        try:
            while True:
                page = call("/transactions/sync", access_token=access_token, count=500, **({"cursor": position} if position else {}))
                changed += page["added"] + page["modified"]
                removed += [item["transaction_id"] for item in page["removed"]]
                position = page["next_cursor"]
                if not page["has_more"]:
                    return changed, removed, position
        except PlaidError as error:
            # The data changed between pages, so Plaid asks for a fresh start from the old cursor.
            if error.code != "TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION":
                raise
    raise PlaidError("TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION")


def is_genuine_webhook(body: bytes, token: str) -> bool:
    """Check that Plaid signed this exact body within the last few minutes."""
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "ES256":
            return False
        key_id = str(header["kid"])
        if key_id not in _webhook_keys:
            _webhook_keys[key_id] = call("/webhook_verification_key/get", key_id=key_id)["key"]
        claims = jwt.decode(token, jwt.PyJWK.from_dict(_webhook_keys[key_id], algorithm="ES256").key, algorithms=["ES256"], leeway=30)
        fresh = time.time() - claims["iat"] <= WEBHOOK_MAX_AGE
        return fresh and hmac.compare_digest(str(claims["request_body_sha256"]), hashlib.sha256(body).hexdigest())
    except (jwt.PyJWTError, PlaidError, KeyError, TypeError):
        return False
