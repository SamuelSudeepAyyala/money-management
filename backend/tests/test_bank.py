import hashlib
import json
import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import delete, select

from test_api import client

from app import plaid
from app.bank_categories import EXPENSES, INCOME, category_for
from app.bank_sync import sync_in_background
from app.config import settings
from app.db import SessionLocal
from app.models import Account, BankAccount, BankConnection
from app.schemas import EXPENSE_CATEGORIES, INCOME_CATEGORIES


class FakePlaid:
    """Stands in for Plaid's API: one bank with accounts and batches of transaction updates."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.kind = "production"
        self.batches: list[dict[str, Any]] = []
        self.accounts = [self.account("chk", "Checking", "depository", "checking", "1000.00"), self.account("card", "Card", "credit", "credit card", "50.00"), self.account("car", "Car loan", "loan", "auto", "9000.00")]
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail: dict[str, str] = {}
        self.finished = True
        self.live: dict[str, tuple[str | None, str | None]] = {}  # Live (available, current) by account key.
        self.updated_at: datetime | None = None  # When the cached balances are from. None means just now.
        self.delay = 0.0

    def account(self, key: str, name: str, kind: str, subtype: str, balance: str) -> dict[str, Any]:
        return {"account_id": f"{self.name}-{key}", "name": name, "mask": "1234", "type": kind, "subtype": subtype, "balances": {"current": Decimal(balance), "available": None, "iso_currency_code": "USD"}}

    def add(self, *added: dict[str, Any], modified: tuple[dict[str, Any], ...] = (), removed: tuple[str, ...] = ()) -> None:
        self.batches.append({"added": list(added), "modified": list(modified), "removed": [{"transaction_id": f"{self.name}-{item}"} for item in removed]})

    def tx(self, key: str, amount: str, day: str = "2026-10-05", account: str = "chk", name: str = "Shop", code: str = "GENERAL_MERCHANDISE_OTHER", pending: bool = False, was: str | None = None) -> dict[str, Any]:
        primary = next((item for item in ("TRANSFER_IN", "TRANSFER_OUT", "LOAN_PAYMENTS", "GENERAL_MERCHANDISE", "FOOD_AND_DRINK", "INCOME") if code.startswith(item)), code)
        return {"transaction_id": f"{self.name}-{key}", "account_id": f"{self.name}-{account}", "amount": Decimal(amount), "date": day, "authorized_date": None, "name": name, "merchant_name": None, "pending": pending, "pending_transaction_id": f"{self.name}-{was}" if was else None, "personal_finance_category": {"primary": primary, "detailed": code}}

    def live_balances(self, item: dict[str, Any]) -> dict[str, Decimal | None]:
        available, current = self.live.get(item["account_id"].rsplit("-", 1)[1], (None, str(item["balances"]["current"])))
        return {"available": None if available is None else Decimal(available), "current": None if current is None else Decimal(current)}

    def __call__(self, path: str, **body: Any) -> dict[str, Any]:
        self.calls.append((path, body))
        token = str(body.get("access_token", ""))
        code = self.fail.get(path) or self.fail.get(f"{path} {token.rsplit('-', 1)[-1]}")  # "path 2" fails only for the second bank.
        if code:
            raise plaid.PlaidError(code)
        if path == "/link/token/create":
            return {"link_token": f"link-{self.name}", "hosted_link_url": "https://secure.plaid.com/hl/test"}
        if path == "/link/token/get":
            result = {"item_add_results": [{"public_token": "public", "institution": {"name": "Test Bank", "institution_id": f"ins-{self.name}"}}]}
            return {"link_sessions": [{"finished_at": "2026-10-01T00:00:00Z", "results": result}] if self.finished else []}
        if path == "/item/public_token/exchange":
            number = sum(item[0] == path for item in self.calls)
            return {"access_token": f"access-{self.kind}-{self.name}-{number}", "item_id": f"item-{self.name}-{number}"}
        if path == "/item/get":
            return {"status": {"transactions": {"last_successful_update": (self.updated_at or datetime.now(timezone.utc)).isoformat()}}}
        if path in {"/accounts/get", "/accounts/balance/get"}:
            accounts = self.accounts
            if path == "/accounts/balance/get":
                time.sleep(self.delay)
                accounts = [{**item, "balances": {**item["balances"], **self.live_balances(item)}} for item in accounts]
            suffix = body["access_token"].rsplit("-", 1)[1]
            return {"accounts": accounts if suffix == "1" else [{**item, "account_id": f"{item['account_id']}-{suffix}"} for item in accounts]}
        if path == "/transactions/sync":
            position = int(body.get("cursor") or 0)
            page = self.batches[position] if position < len(self.batches) else {"added": [], "modified": [], "removed": []}
            position = min(position + 1, len(self.batches))
            return {**page, "next_cursor": str(position) if position else "", "has_more": position < len(self.batches)}
        return {}


@pytest.fixture()
def bank(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePlaid]:
    email = f"bank{hashlib.sha256(request.node.name.encode()).hexdigest()[:20]}@example.com"
    monkeypatch.setattr(settings, "plaid_client_id", "id")
    monkeypatch.setattr(settings, "plaid_secret", "secret")
    monkeypatch.setattr(settings, "bank_link_emails", email.upper())
    fake = FakePlaid(request.node.name)
    monkeypatch.setattr(plaid, "call", fake)
    token = client.post("/api/auth/register", json={"email": email, "display_name": "Bank", "password": "a-strong-password-123"}).json()["access_token"]
    client.cookies.clear()
    client.headers["Authorization"] = f"Bearer {token}"
    yield fake
    del client.headers["Authorization"]
    with SessionLocal() as db:  # The catch-up covers every user, so leave no banks for the next test.
        db.execute(delete(BankConnection))
        db.commit()


def ok(response: Any) -> Any:
    assert response.status_code < 300, response.text
    return response.json()


def connect(existing: int | None = None) -> dict[str, Any]:
    ok(client.post("/api/bank/link", json={}))
    connection = ok(client.post("/api/bank/finish"))["connections"][-1]
    assert connection["status"] == "choose"
    choices = [{"id": item["id"], "action": "existing", "account_id": existing} if existing and item["name"] == "Checking" else {"id": item["id"], "action": "new"} for item in connection["accounts"]]
    return ok(client.put(f"/api/bank/connections/{connection['id']}/accounts", json={"choices": choices}))["connections"][-1]


def entries() -> list[tuple[str, str, str, str]]:
    return sorted((item["name"], item["transaction_type"], item["amount"], item["category"]) for item in ok(client.get("/api/transactions")))


def balances() -> dict[str, Decimal]:
    accounts = {item["id"]: item for item in ok(client.get("/api/accounts"))}
    result = {key: Decimal(item["opening_balance"]) for key, item in accounts.items()}
    for item in ok(client.get("/api/transactions")):
        result[item["account_id"]] += Decimal(item["amount"]) * (1 if item["transaction_type"] == "income" else -1)
    for item in ok(client.get("/api/transfers")):
        result[item["from_account_id"]] -= Decimal(item["amount"])
        result[item["to_account_id"]] += Decimal(item["amount"])
    return {accounts[key]["name"]: value for key, value in result.items()}


def test_link_imports_accounts_and_matches_bank_balances(bank: FakePlaid) -> None:
    bank.add(bank.tx("1", "20.00"), bank.tx("2", "-500.00", name="Pay", code="INCOME_WAGES"))
    bank.add(bank.tx("3", "7.25", account="card", name="Cafe", code="FOOD_AND_DRINK_COFFEE"), bank.tx("4", "99.00", account="car"), bank.tx("5", "0"))
    connection = connect()
    assert connection["status"] == "active" and connection["synced_at"]
    assert [item["name"] for item in connection["accounts"]] == ["Checking", "Card"]  # loans are left out
    assert entries() == [("Cafe", "expense", "7.25", "Dining out"), ("Pay", "income", "500.00", "Salary"), ("Shop", "expense", "20.00", "Shopping")]
    assert balances() == {"Checking 1234": Decimal("1000.00"), "Card 1234": Decimal("-50.00")}
    assert bank.calls[0][1]["hosted_link"]["completion_redirect_uri"].endswith("/money-management/?bank=done")

    bank.accounts[0]["balances"]["current"] = Decimal("970.00")
    bank.add(bank.tx("6", "30.00", name="Shoes"))
    ok(client.post("/api/bank/sync"))
    ok(client.post("/api/bank/sync"))
    assert len(entries()) == 4
    assert balances()["Checking 1234"] == Decimal("970.00")


def test_typed_entries_are_matched_not_doubled(bank: FakePlaid) -> None:
    account = ok(client.post("/api/accounts", json={"name": "Mine", "opening_balance": "5.00"}))["id"]
    for day in ("2026-10-03", "2026-10-04"):
        ok(client.post("/api/transactions", json={"account_id": account, "transaction_type": "expense", "amount": "4.50", "name": "Coffee", "category": "Dining out", "occurred_on": day}))
    bank.add(bank.tx("1", "4.50"), bank.tx("2", "4.50"), bank.tx("3", "4.50", name="Third"), bank.tx("4", "4.50", day="2026-10-20", name="Later"))
    connect(existing=account)
    assert [item[0] for item in entries()] == ["Coffee", "Coffee", "Later", "Third"]
    assert balances()["Mine"] == Decimal("1000.00")
    # The bank taking one back does not delete what the user typed.
    bank.add(removed=("1", "3"))
    ok(client.post("/api/bank/sync"))
    assert [item[0] for item in entries()] == ["Coffee", "Coffee", "Later"]


def test_edits_and_deletions_are_kept(bank: FakePlaid) -> None:
    bank.add(bank.tx("1", "20.00", pending=True), bank.tx("2", "30.00", name="Unwanted"), bank.tx("3", "10.00", name="Raw", pending=True))
    connect()
    records = {item["name"]: item for item in ok(client.get("/api/transactions"))}
    ok(client.put(f"/api/transactions/{records['Shop']['id']}", json={**records["Shop"], "name": "Gift for Mum", "category": "Gifts & donations"}))
    assert client.delete(f"/api/transactions/{records['Unwanted']['id']}").status_code == 204
    # Both pending payments clear, one with a tip. The bank changes the deleted one as well.
    bank.add(bank.tx("1b", "24.00", was="1"), bank.tx("3b", "10.00", name="Clean", was="3"), modified=(bank.tx("2", "31.00", name="Unwanted"),), removed=("1", "3"))
    ok(client.post("/api/bank/sync"))
    assert entries() == [("Clean", "expense", "10.00", "Shopping"), ("Gift for Mum", "expense", "24.00", "Gifts & donations")]
    assert balances()["Checking 1234"] == Decimal("1000.00")


def test_card_payment_becomes_one_transfer(bank: FakePlaid) -> None:
    bank.add(bank.tx("out", "200.00", name="Card payment", code="LOAN_PAYMENTS_CREDIT_CARD_PAYMENT"), bank.tx("friend", "60.00", name="Zelle", code="TRANSFER_OUT_ACCOUNT_TRANSFER"))
    connect()
    assert [item[0] for item in entries()] == ["Card payment", "Zelle"]
    bank.add(bank.tx("in", "-200.00", day="2026-10-07", account="card", name="Thank you", code="LOAN_PAYMENTS_CREDIT_CARD_PAYMENT"))
    ok(client.post("/api/bank/sync"))
    assert [item[0] for item in entries()] == ["Zelle"]
    transfer = ok(client.get("/api/transfers"))
    assert [(item["amount"], item["occurred_on"]) for item in transfer] == [("200.00", "2026-10-05")]
    assert balances() == {"Checking 1234": Decimal("1000.00"), "Card 1234": Decimal("-50.00")}
    # If the bank takes one half back, the other half shows again.
    bank.add(removed=("in",))
    ok(client.post("/api/bank/sync"))
    assert ok(client.get("/api/transfers")) == []
    assert [item[0] for item in entries()] == ["Card payment", "Zelle"]


def test_a_typed_entry_keeps_its_details_when_the_bank_changes(bank: FakePlaid) -> None:
    account = ok(client.post("/api/accounts", json={"name": "Mine", "opening_balance": "0.00"}))["id"]
    typed = ok(client.post("/api/transactions", json={"account_id": account, "transaction_type": "expense", "amount": "20.00", "name": "Dinner", "category": "Dining out", "notes": "With Ana", "occurred_on": "2026-10-04"}))
    bank.add(bank.tx("1", "20.00", pending=True))
    connect(existing=account)
    bank.add(bank.tx("1b", "24.00", was="1"), removed=("1",))
    ok(client.post("/api/bank/sync"))
    assert ok(client.get("/api/transactions")) == [typed]
    bank.add(modified=(bank.tx("1b", "-25.00"),))
    ok(client.post("/api/bank/sync"))
    assert ok(client.get("/api/transactions")) == [typed]
    assert balances()["Mine"] == Decimal("1000.00")


@pytest.mark.parametrize("half", ["out", "in"])
@pytest.mark.parametrize("edit", [{"category": "Refund"}, {"notes": "Paid for the trip"}])
def test_edited_entries_are_not_turned_into_a_transfer(bank: FakePlaid, edit: dict[str, str], half: str) -> None:
    payment = {"name": "Payment", "code": "LOAN_PAYMENTS_CREDIT_CARD_PAYMENT"}
    halves = {"out": bank.tx("out", "200.00", **payment), "in": bank.tx("in", "-200.00", account="card", **payment)}
    bank.add(halves.pop(half))
    connect()
    record = ok(client.get("/api/transactions"))[0]
    if "category" in edit and half == "out":
        edit = {"category": "Entertainment"}
    edited = ok(client.put(f"/api/transactions/{record['id']}", json={**record, **edit}))
    bank.add(*halves.values())
    ok(client.post("/api/bank/sync"))
    assert ok(client.get("/api/transfers")) == []
    assert edited in ok(client.get("/api/transactions")) and len(entries()) == 2
    assert balances() == {"Checking 1234": Decimal("1000.00"), "Card 1234": Decimal("-50.00")}


def test_typed_transfer_is_matched_by_both_halves(bank: FakePlaid) -> None:
    connect()
    accounts = {item["name"]: item["id"] for item in ok(client.get("/api/accounts"))}
    ok(client.post("/api/transfers", json={"from_account_id": accounts["Checking 1234"], "to_account_id": accounts["Card 1234"], "amount": "75.00", "occurred_on": "2026-10-04"}))
    bank.add(bank.tx("out", "75.00"), bank.tx("in", "-75.00", account="card"))
    ok(client.post("/api/bank/sync"))
    assert entries() == [] and len(ok(client.get("/api/transfers"))) == 1


def test_expired_login_is_shown_and_repaired(bank: FakePlaid) -> None:
    connection = connect()
    bank.fail["/transactions/sync"] = "ITEM_LOGIN_REQUIRED"
    assert ok(client.post("/api/bank/sync"))["connections"][0]["status"] == "login_required"
    ok(client.post("/api/bank/link", json={"connection_id": connection["id"]}))
    request = bank.calls[-1][1]
    assert request["access_token"].startswith("access-") and "products" not in request
    bank.fail.clear()
    state = ok(client.post("/api/bank/finish"))
    assert state["connections"][0]["status"] == "active" and not state["waiting"]
    assert sum(path == "/item/public_token/exchange" for path, _ in bank.calls) == 1


def test_unfinished_and_repeated_links(bank: FakePlaid) -> None:
    bank.finished = False
    ok(client.post("/api/bank/link", json={}))
    state = ok(client.post("/api/bank/finish"))
    assert state["waiting"] and state["connections"] == []
    bank.finished = True
    state = ok(client.post("/api/bank/finish"))
    assert not state["waiting"] and len(state["connections"]) == 1
    ok(client.post("/api/bank/link", json={}))
    state = ok(client.post("/api/bank/finish"))
    assert state["message"] == "That bank is already linked." and len(state["connections"]) == 1
    removed = [body["access_token"] for path, body in bank.calls if path == "/item/remove"]
    assert len(removed) == 1 and removed[0].endswith("-2")


@pytest.mark.parametrize("left_over", ["environment", "age"])
def test_abandoned_sign_in_never_blocks_a_new_one(bank: FakePlaid, monkeypatch: pytest.MonkeyPatch, left_over: str) -> None:
    bank.finished = False
    ok(client.post("/api/bank/link", json={}))
    with SessionLocal() as db:
        connection = db.scalars(select(BankConnection).order_by(BankConnection.id.desc())).first()
        if left_over == "environment":
            connection.link_token = "link-sandbox-123"
        else:
            connection.created_at = datetime.now(timezone.utc) - timedelta(days=2)
        db.commit()
    monkeypatch.setattr(settings, "plaid_env", "production")
    bank.fail["/link/token/get"] = "INVALID_INPUT"
    assert not ok(client.post("/api/bank/finish"))["waiting"]
    ok(client.post("/api/bank/link", json={}))
    bank.fail.clear()
    bank.finished = True
    assert len(ok(client.post("/api/bank/finish"))["connections"]) == 1


def test_disconnect_keeps_real_records_and_clears_test_ones(bank: FakePlaid) -> None:
    bank.add(bank.tx("1", "20.00"))
    connection = connect()
    assert ok(client.delete(f"/api/bank/connections/{connection['id']}"))["connections"] == []
    assert len(entries()) == 1

    bank.kind, bank.name = "sandbox", bank.name + "-test"
    bank.accounts = [bank.account("chk", "Fake", "depository", "checking", "1.00")]
    bank.batches.clear()
    bank.add(bank.tx("1", "9.00", name="Fake shop"))
    # The first connection used exchange number 1, so this item is number 2.
    bank.batches[0]["added"][0]["account_id"] += "-2"
    account = ok(client.get("/api/accounts"))[0]["id"]
    ok(client.post("/api/bank/link", json={}))
    pending = ok(client.post("/api/bank/finish"))["connections"][0]
    path = f"/api/bank/connections/{pending['id']}/accounts"
    assert client.put(path, json={"choices": [{"id": pending["accounts"][0]["id"], "action": "existing", "account_id": account}]}).status_code == 422
    ok(client.put(path, json={"choices": [{"id": pending["accounts"][0]["id"], "action": "new"}]}))
    assert [item[0] for item in entries()] == ["Fake shop", "Shop"]
    ok(client.delete(f"/api/bank/connections/{pending['id']}"))
    assert [item[0] for item in entries()] == ["Shop"]
    assert "Test Fake 1234" not in balances()


def test_only_chosen_emails_can_link(bank: FakePlaid, monkeypatch: pytest.MonkeyPatch) -> None:
    connection = connect()
    other = client.post("/api/auth/register", json={"email": "bank-stranger@example.com", "display_name": "Other", "password": "a-strong-password-123"}).json()["access_token"]
    client.cookies.clear()
    stranger = {"Authorization": f"Bearer {other}"}
    assert ok(client.get("/api/bank", headers=stranger)) == {"available": False, "test_mode": False, "waiting": False, "message": None, "live_calls_this_month": 0, "connections": []}
    assert client.post("/api/bank/link", headers=stranger, json={}).status_code == 403
    monkeypatch.setattr(settings, "bank_link_emails", settings.bank_link_emails + ",bank-stranger@example.com")
    assert client.delete(f"/api/bank/connections/{connection['id']}", headers=stranger).status_code == 404
    monkeypatch.setattr(settings, "plaid_secret", "")
    assert client.post("/api/bank/link", json={}).status_code == 403


def test_secrets_are_encrypted_and_never_returned(bank: FakePlaid) -> None:
    connect()
    with SessionLocal() as db:
        raw = str(db.connection().exec_driver_sql("SELECT access_token, institution, cursor FROM bank_connections").fetchall())
    assert "access-" not in raw and "Test Bank" not in raw
    assert "access-" not in client.get("/api/bank").text + client.get("/api/export").text


def test_webhook_needs_a_genuine_signature(bank: FakePlaid, monkeypatch: pytest.MonkeyPatch) -> None:
    connect()
    private = ec.generate_private_key(ec.SECP256R1())
    key = {**json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key())), "alg": "ES256", "kid": "key", "use": "sig"}
    monkeypatch.setattr(plaid, "_webhook_keys", {"key": key})
    body = json.dumps({"webhook_type": "TRANSACTIONS", "webhook_code": "SYNC_UPDATES_AVAILABLE", "item_id": f"item-{bank.name}-1"}).encode()

    def send(payload: bytes = body, age: int = 0, signer: Any = private) -> int:
        token = jwt.encode({"iat": int(time.time()) - age, "request_body_sha256": hashlib.sha256(body).hexdigest()}, signer, algorithm="ES256", headers={"kid": "key"})
        return client.post("/api/bank/webhook", content=payload, headers={"Plaid-Verification": token}).status_code

    bank.add(bank.tx("1", "20.00"))
    assert client.post("/api/bank/webhook", content=body).status_code == 401
    assert [send(body + b" "), send(age=600), send(signer=ec.generate_private_key(ec.SECP256R1()))] == [401, 401, 401]
    assert entries() == []
    assert send() == 200
    assert len(entries()) == 1


def test_overlapping_updates_import_once(bank: FakePlaid, monkeypatch: pytest.MonkeyPatch) -> None:
    connection = connect()
    bank.add(bank.tx("1", "20.00"))
    fetch = plaid.transaction_updates
    nested = []

    def overlapping(token: str, cursor: str | None) -> Any:
        result = fetch(token, cursor)
        if not nested:
            nested.append(True)
            sync_in_background(connection["id"])
        return result

    monkeypatch.setattr(plaid, "transaction_updates", overlapping)
    ok(client.post("/api/bank/sync"))
    assert len(entries()) == 1


def test_widget_refresh_updates_a_stale_bank(bank: FakePlaid) -> None:
    connection = connect()
    key = ok(client.post("/api/widget-keys", json={"name": "Phone"}))["key"]
    bank.add(bank.tx("1", "20.00"))
    headers = {"Authorization": f"Bearer {key}"}
    ok(client.get("/api/widget/summary?today=2026-10-06", headers=headers))
    assert entries() == []
    with SessionLocal() as db:
        db.scalar(select(BankConnection).where(BankConnection.id == connection["id"])).checked_at = None
        db.commit()
    ok(client.get("/api/widget/summary?today=2026-10-06", headers=headers))
    assert ok(client.get("/api/widget/summary?today=2026-10-06", headers=headers))["spending"] == "20.00"


def set_times(connection_id: int, synced_hours: float, checked_hours: float | None = None, status: str = "active") -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        connection = db.get(BankConnection, connection_id)
        connection.synced_at = now - timedelta(hours=synced_hours)
        connection.checked_at = now - timedelta(hours=synced_hours if checked_hours is None else checked_hours)
        connection.status = status
        db.commit()


def widget_problems() -> list[dict[str, str]]:
    key = ok(client.post("/api/widget-keys", json={"name": "Phone"}))["key"]
    return ok(client.get("/api/widget/summary?today=2026-10-06", headers={"Authorization": f"Bearer {key}"}))["bank_problems"]


@pytest.mark.parametrize(("status", "synced_hours", "expected"), [
    ("active", 1, []),
    ("error", 1, []),  # One failed check is not worth a warning: it is tried again.
    ("active", 47, []),
    ("error", 49, ["not_updating"]),
    ("active", 49, ["not_updating"]),
    ("login_required", 1, ["sign_in"]),
])
def test_widget_reports_a_bank_that_stopped_updating(bank: FakePlaid, status: str, synced_hours: float, expected: list[str]) -> None:
    connection = connect()
    set_times(connection["id"], synced_hours, checked_hours=0, status=status)
    assert widget_problems() == [{"bank": "Test Bank", "problem": problem} for problem in expected]


def test_widget_ignores_a_bank_that_feeds_no_shown_account(bank: FakePlaid) -> None:
    connection = connect()
    set_times(connection["id"], 1, status="login_required")
    with SessionLocal() as db:
        for account in db.scalars(select(Account).join(BankAccount, BankAccount.account_id == Account.id).where(BankAccount.connection_id == connection["id"])):
            account.is_archived = True
        db.commit()
    assert widget_problems() == []


def catch_up(bank: FakePlaid) -> int:
    """Run the daily job as the scheduler does, without signing in. Returns how many banks it asked Plaid about."""
    bank.calls.clear()
    response = client.post("/api/bank/catch-up", headers={"Authorization": ""})
    assert (response.status_code, response.json()) == (200, {"status": "ok"})
    return sum(path == "/accounts/get" for path, _ in bank.calls)


def test_catch_up_imports_what_a_missed_webhook_left_behind(bank: FakePlaid) -> None:
    connection = connect()
    bank.add(bank.tx("1", "20.00"))
    assert catch_up(bank) == 0  # Just synced.
    assert entries() == []
    set_times(connection["id"], 21)
    assert catch_up(bank) == 1
    assert len(entries()) == 1
    assert catch_up(bank) == 0
    assert len(entries()) == 1


def test_catch_up_skips_banks_that_need_the_user(bank: FakePlaid, monkeypatch: pytest.MonkeyPatch) -> None:
    connection = connect()
    for status in ("login_required", "choose", "linking"):
        set_times(connection["id"], 48, status=status)
        assert catch_up(bank) == 0
    set_times(connection["id"], 48)
    monkeypatch.setattr(settings, "plaid_secret", "")
    assert catch_up(bank) == 0


def test_catch_up_tries_a_failed_bank_again_but_not_at_once(bank: FakePlaid) -> None:
    connection = connect()
    set_times(connection["id"], 21)
    bank.fail["/accounts/get"] = "INTERNAL_SERVER_ERROR"
    assert catch_up(bank) == 1
    assert catch_up(bank) == 0
    del bank.fail["/accounts/get"]
    set_times(connection["id"], 21, checked_hours=0.5, status="error")
    assert catch_up(bank) == 1
    assert ok(client.get("/api/bank"))["connections"][-1]["status"] == "active"


def test_catch_up_continues_after_one_bank_breaks(bank: FakePlaid, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    first = connect()
    monkeypatch.setattr(bank, "accounts", [{**item, "mask": "9999"} for item in bank.accounts])
    second = connect()
    assert first["id"] != second["id"]
    bank.add(bank.tx("1", "20.00"))
    for item in (first, second):
        set_times(item["id"], 21)
    updates = plaid.transaction_updates
    seen = []

    def breaks_once(token: str, cursor: str | None) -> Any:
        seen.append(token)
        if len(seen) == 1:
            raise RuntimeError("private detail")
        return updates(token, cursor)

    monkeypatch.setattr(plaid, "transaction_updates", breaks_once)
    assert catch_up(bank) == 2
    assert len(set(seen)) == 2
    assert "RuntimeError" in caplog.text and "private detail" not in caplog.text


def test_sync_restarts_when_pages_change(monkeypatch: pytest.MonkeyPatch) -> None:
    cursors = []

    def call(path: str, **body: Any) -> dict[str, Any]:
        cursors.append(body.get("cursor"))
        if len(cursors) == 2:
            raise plaid.PlaidError("TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION")
        return {"added": [len(cursors)], "modified": [], "removed": [], "next_cursor": f"c{len(cursors)}", "has_more": len(cursors) != 4}

    monkeypatch.setattr(plaid, "call", call)
    assert plaid.transaction_updates("token", "start") == ([3, 4], [], "c4")
    assert cursors == ["start", "c1", "start", "c3"]


def test_categories_exist_in_moneyflow() -> None:
    assert set(EXPENSES.values()) <= EXPENSE_CATEGORIES and set(INCOME.values()) <= INCOME_CATEGORIES
    assert category_for("FOOD_AND_DRINK", "FOOD_AND_DRINK_GROCERIES", False) == "Food & groceries"
    assert category_for("GENERAL_MERCHANDISE", "GENERAL_MERCHANDISE_SUPERSTORES", True) == "Refund"
    assert category_for("SOMETHING_NEW", "", False) == "Other"
    assert category_for("SOMETHING_NEW", "", True) == "Other income"
