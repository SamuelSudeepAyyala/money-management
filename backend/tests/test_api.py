import os
import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["DATABASE_URL"] = "sqlite:///./test_moneyflow.db"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough"

import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text

from app.db import Base, SessionLocal, engine
from app.main import app, attach_auth_cookie
from app.migrations import run_startup_migrations
from app.models import RecurringBill, Transaction


Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
client = TestClient(app)


def test_register_login_and_private_records() -> None:
    first = client.post("/api/auth/register", json={"email": "sam@example.com", "display_name": "Sam", "password": "a-strong-password-123"})
    assert first.status_code == 201
    token = first.json()["access_token"]
    assert "moneyflow_access_token=" in first.headers["set-cookie"]
    headers = {"Authorization": f"Bearer {token}"}

    account = client.post("/api/accounts", headers=headers, json={"name": "Checking", "account_type": "checking", "currency": "USD", "opening_balance": "100.00"})
    assert account.status_code == 201
    account_id = account.json()["id"]
    updated_account = client.put(f"/api/accounts/{account_id}", headers=headers, json={"name": "Primary checking", "account_type": "checking", "currency": "USD", "opening_balance": "125.00"})
    assert updated_account.status_code == 200
    assert updated_account.json()["name"] == "Primary checking"
    with engine.connect() as connection:
        raw_account = connection.execute(text("SELECT name, opening_balance FROM accounts WHERE id = :id"), {"id": account_id}).one()
        assert raw_account.name.startswith("v1:")
        assert raw_account.opening_balance.startswith("v1:")
    transfer = client.post("/api/transfers", headers=headers, json={"from_account_id": account_id, "to_account_id": account_id, "amount": "10.00", "occurred_on": "2026-09-02"})
    assert transfer.status_code == 422
    transaction = client.post("/api/transactions", headers=headers, json={"account_id": account_id, "transaction_type": "expense", "amount": "12.50", "name": "Coffee", "category": "Food & groceries"})
    assert transaction.status_code == 201
    assert len(client.get("/api/transactions", headers=headers).json()) == 1
    edited_transaction = client.put(f"/api/transactions/{transaction.json()['id']}", headers=headers, json={"account_id": account_id, "transaction_type": "expense", "amount": "15.25", "name": "Updated coffee", "category": "Dining out", "notes": "Corrected amount", "occurred_on": "2026-09-02"})
    assert edited_transaction.status_code == 200
    assert edited_transaction.json()["name"] == "Updated coffee"
    assert edited_transaction.json()["amount"] == "15.25"
    with engine.connect() as connection:
        raw_transaction = connection.execute(text("SELECT amount, name FROM transactions WHERE account_id = :id"), {"id": account_id}).one()
        assert raw_transaction.amount.startswith("v1:")
        assert raw_transaction.name.startswith("v1:")
    assert client.get("/api/me").json()["email"] == "sam@example.com"
    assert client.delete(f"/api/transactions/{transaction.json()['id']}", headers=headers).status_code == 204
    assert client.get("/api/transactions", headers=headers).json() == []

    second = client.post("/api/auth/register", json={"email": "friend@example.com", "display_name": "Friend", "password": "another-strong-password"})
    friend_token = second.json()["access_token"]
    assert client.get("/api/transactions", headers={"Authorization": f"Bearer {friend_token}"}).json() == []

    budget = client.post("/api/budgets", headers=headers, json={"category": "Food", "monthly_limit": "400.00"})
    loan = client.post("/api/loans", headers=headers, json={"name": "Student loan", "remaining_balance": "15000.00", "minimum_payment": "223.67", "interest_rate": "11.740", "due_date": "2026-09-11"})
    goal = client.post("/api/goals", headers=headers, json={"name": "Emergency fund", "target_amount": "5000.00", "current_amount": "500.00"})
    assert budget.status_code == 201 and loan.status_code == 201 and goal.status_code == 201
    assert len(client.get("/api/budgets", headers=headers).json()) == 1
    assert len(client.get("/api/loans", headers=headers).json()) == 1
    assert len(client.get("/api/goals", headers=headers).json()) == 1
    friend_headers = {"Authorization": f"Bearer {friend_token}"}
    assert client.get("/api/budgets", headers=friend_headers).json() == []
    assert client.get("/api/loans", headers=friend_headers).json() == []
    assert client.get("/api/goals", headers=friend_headers).json() == []
    assert client.put(f"/api/budgets/{budget.json()['id']}", headers=headers, json={"category": "Housing", "monthly_limit": "450.00"}).status_code == 200
    assert client.put(f"/api/loans/{loan.json()['id']}", headers=headers, json={"name": "Updated student loan", "remaining_balance": "15000.00", "minimum_payment": "223.67", "interest_rate": "11.740", "due_date": "2026-09-12"}).status_code == 200
    assert client.put(f"/api/goals/{goal.json()['id']}", headers=headers, json={"name": "Updated emergency fund", "target_amount": "6000.00", "current_amount": "500.00"}).status_code == 200
    loan_id = loan.json()["id"]
    payment = client.post(f"/api/loans/{loan_id}/payments", headers=headers, json={"amount": "223.67", "principal_amount": "180.00", "interest_amount": "43.67", "paid_on": "2026-09-11"})
    assert payment.status_code == 201
    assert len(client.get(f"/api/loans/{loan_id}/payments", headers=headers).json()) == 1
    assert client.get(f"/api/loans/{loan_id}/payments", headers=friend_headers).status_code == 404
    assert client.delete(f"/api/loans/{loan_id}/payments/{payment.json()['id']}", headers=headers).status_code == 204
    assert client.delete(f"/api/budgets/{budget.json()['id']}", headers=headers).status_code == 204
    assert client.delete(f"/api/loans/{loan.json()['id']}", headers=headers).status_code == 204
    assert client.delete(f"/api/goals/{goal.json()['id']}", headers=headers).status_code == 204
    bill = client.post("/api/recurring-bills", headers=headers, json={"name": "Rent", "amount": "1450.00", "category": "Housing", "frequency": "monthly", "next_due": "2026-09-15"})
    assert bill.status_code == 201
    assert len(client.get("/api/recurring-bills", headers=headers).json()) == 1
    assert client.get("/api/recurring-bills", headers=friend_headers).json() == []
    paid = client.post(f"/api/recurring-bills/{bill.json()['id']}/pay", headers=headers, json={"account_id": account_id, "occurred_on": "2026-09-15"})
    assert paid.status_code == 200 and paid.json()["next_due"] == "2026-10-15"
    assert client.get("/api/transactions", headers=headers).json()[0]["name"] == "Rent"
    assert client.put(f"/api/recurring-bills/{bill.json()['id']}", headers=headers, json={"name": "Updated rent", "amount": "1500.00", "category": "Housing", "frequency": "monthly", "next_due": "2026-09-16"}).status_code == 200
    skipped = client.post(f"/api/recurring-bills/{bill.json()['id']}/status", headers=headers, json={"status": "skipped", "occurrence_on": "2026-09-16"})
    assert skipped.status_code == 200 and skipped.json()["last_status"] == "skipped" and skipped.json()["next_due"] == "2026-10-16"
    assert client.post(f"/api/recurring-bills/{bill.json()['id']}/status", headers=headers, json={"status": "postponed", "occurrence_on": "2026-09-16", "next_due": "2026-09-23"}).status_code == 409
    assert client.delete(f"/api/recurring-bills/{bill.json()['id']}", headers=headers).status_code == 204


def test_bad_password_is_rejected() -> None:
    response = client.post("/api/auth/login", json={"email": "sam@example.com", "password": "wrong-password"})
    assert response.status_code == 401


def test_insurance_bill_payment_keeps_finances_loadable() -> None:
    registered = client.post("/api/auth/register", json={"email": "insurance@example.com", "display_name": "Insured", "password": "a-strong-password-123"})
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    account_id = client.post("/api/accounts", headers=headers, json={"name": "Checking", "account_type": "checking", "currency": "USD", "opening_balance": "500.00"}).json()["id"]
    bill = client.post("/api/recurring-bills", headers=headers, json={"name": "Car insurance", "amount": "120.00", "category": "Insurance", "frequency": "monthly", "next_due": "2026-09-15"})
    assert bill.status_code == 201
    assert client.post(f"/api/recurring-bills/{bill.json()['id']}/pay", headers=headers, json={"account_id": account_id, "occurred_on": "2026-09-15"}).status_code == 200

    for path in ("accounts", "transactions", "transfers", "budgets", "loans", "goals", "recurring-bills"):
        assert client.get(f"/api/{path}", headers=headers).status_code == 200, path
    transaction = client.get("/api/transactions", headers=headers).json()[0]
    assert (transaction["name"], transaction["category"]) == ("Car insurance", "Insurance")

    edited = client.put(f"/api/transactions/{transaction['id']}", headers=headers, json={**transaction, "amount": "125.00"})
    assert edited.status_code == 200 and edited.json()["category"] == "Insurance"
    assert client.delete(f"/api/transactions/{transaction['id']}", headers=headers).status_code == 204
    assert client.get("/api/transactions", headers=headers).json() == []


def test_stored_records_with_unlisted_categories_still_load() -> None:
    registered = client.post("/api/auth/register", json={"email": "legacy@example.com", "display_name": "Legacy", "password": "a-strong-password-123"})
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    account_id = client.post("/api/accounts", headers=headers, json={"name": "Checking"}).json()["id"]
    user_id = registered.json()["user"]["id"]
    with SessionLocal() as db:
        db.add(Transaction(user_id=user_id, account_id=account_id, transaction_type="expense", amount=Decimal("10.00"), name="Old entry", category="Retired category", occurred_on=date(2026, 9, 1)))
        db.add(RecurringBill(user_id=user_id, name="Old bill", amount=Decimal("10.00"), category="Retired category", frequency="monthly", next_due=date(2026, 9, 1)))
        db.commit()

    for path in ("transactions", "recurring-bills"):
        response = client.get(f"/api/{path}", headers=headers)
        assert response.status_code == 200 and response.json()[0]["category"] == "Retired category"

    new_transaction = {"account_id": account_id, "transaction_type": "expense", "amount": "10.00", "name": "New", "category": "Retired category"}
    new_bill = {"name": "New", "amount": "10.00", "category": "Retired category", "frequency": "monthly", "next_due": "2026-10-01"}
    assert client.post("/api/transactions", headers=headers, json=new_transaction).status_code == 422
    assert client.post("/api/recurring-bills", headers=headers, json=new_bill).status_code == 422


@pytest.fixture(scope="module")
def bill_headers() -> dict[str, str]:
    registered = client.post("/api/auth/register", json={"email": "bills@example.com", "display_name": "Bills", "password": "a-strong-password-123"})
    return {"Authorization": f"Bearer {registered.json()['access_token']}"}


def create_bill(headers: dict[str, str], frequency: str, next_due: str) -> int:
    return client.post("/api/recurring-bills", headers=headers, json={"name": "Bill", "amount": "10.00", "frequency": frequency, "next_due": next_due}).json()["id"]


@pytest.mark.parametrize(("frequency", "due", "expected"), [
    ("weekly", "2026-01-15", "2026-01-22"),
    ("weekly", "2026-12-28", "2027-01-04"),
    ("monthly", "2026-01-15", "2026-02-15"),
    ("monthly", "2026-01-31", "2026-02-28"),
    ("monthly", "2028-01-31", "2028-02-29"),
    ("monthly", "2026-03-31", "2026-04-30"),
    ("monthly", "2026-12-31", "2027-01-31"),
    ("yearly", "2026-01-15", "2027-01-15"),
    ("yearly", "2028-02-29", "2029-02-28"),
])
def test_skip_and_pay_advance_one_billing_period(bill_headers: dict[str, str], frequency: str, due: str, expected: str) -> None:
    skipped_id = create_bill(bill_headers, frequency, due)
    # Older clients still send their own next_due, which must not win over the bill's frequency.
    skipped = client.post(f"/api/recurring-bills/{skipped_id}/status", headers=bill_headers, json={"status": "skipped", "occurrence_on": due, "next_due": due})
    assert skipped.status_code == 200 and skipped.json()["next_due"] == expected

    account_id = client.post("/api/accounts", headers=bill_headers, json={"name": "Checking", "account_type": "checking", "currency": "USD", "opening_balance": "100.00"}).json()["id"]
    paid = client.post(f"/api/recurring-bills/{create_bill(bill_headers, frequency, due)}/pay", headers=bill_headers, json={"account_id": account_id, "occurred_on": due})
    assert paid.status_code == 200 and paid.json()["next_due"] == expected


def pay_bill(headers: dict[str, str], bill_id: int, occurred_on: str) -> str:
    account_id = client.post("/api/accounts", headers=headers, json={"name": "Checking", "account_type": "checking", "currency": "USD", "opening_balance": "100.00"}).json()["id"]
    paid = client.post(f"/api/recurring-bills/{bill_id}/pay", headers=headers, json={"account_id": account_id, "occurred_on": occurred_on})
    assert paid.status_code == 200
    return paid.json()["next_due"]


def skip_bill(headers: dict[str, str], bill_id: int, occurrence_on: str) -> str:
    skipped = client.post(f"/api/recurring-bills/{bill_id}/status", headers=headers, json={"status": "skipped", "occurrence_on": occurrence_on})
    assert skipped.status_code == 200
    return skipped.json()["next_due"]


@pytest.mark.parametrize("move", [pay_bill, skip_bill])
@pytest.mark.parametrize(("frequency", "dates"), [
    ("monthly", ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"]),
    ("monthly", ["2027-12-30", "2028-01-30", "2028-02-29", "2028-03-30"]),
    ("yearly", ["2028-02-29", "2029-02-28", "2030-02-28", "2031-02-28", "2032-02-29"]),
])
def test_bill_returns_to_its_due_day_after_short_months(bill_headers: dict[str, str], move: Callable[[dict[str, str], int, str], str], frequency: str, dates: list[str]) -> None:
    bill_id = create_bill(bill_headers, frequency, dates[0])
    for due, expected in zip(dates, dates[1:]):
        assert move(bill_headers, bill_id, due) == expected


@pytest.mark.parametrize(("frequency", "due", "paid_on", "expected"), [
    ("monthly", "2027-01-31", "2027-01-30", "2027-02-28"),
    ("monthly", "2027-01-31", "2026-12-15", "2027-02-28"),
    ("weekly", "2027-01-08", "2027-01-05", "2027-01-15"),
    ("yearly", "2027-01-15", "2027-01-10", "2028-01-15"),
    # Late payments still move past every date that has gone by.
    ("monthly", "2027-01-31", "2027-03-05", "2027-03-31"),
])
def test_payment_moves_due_date_when_early_or_late(bill_headers: dict[str, str], frequency: str, due: str, paid_on: str, expected: str) -> None:
    assert pay_bill(bill_headers, create_bill(bill_headers, frequency, due), paid_on) == expected


@pytest.mark.parametrize(("frequency", "due", "postponed_to", "expected"), [
    ("monthly", "2027-01-15", "2027-01-22", "2027-02-15"),
    ("monthly", "2027-01-31", "2027-02-07", "2027-02-28"),
    ("yearly", "2026-12-28", "2027-01-04", "2027-12-28"),
])
def test_postponing_moves_only_one_occurrence(bill_headers: dict[str, str], frequency: str, due: str, postponed_to: str, expected: str) -> None:
    bill_id = create_bill(bill_headers, frequency, due)
    assert client.post(f"/api/recurring-bills/{bill_id}/status", headers=bill_headers, json={"status": "postponed", "occurrence_on": due, "next_due": postponed_to}).status_code == 200
    assert pay_bill(bill_headers, bill_id, postponed_to) == expected


def test_editing_a_bill_changes_its_due_day_only_with_its_schedule(bill_headers: dict[str, str]) -> None:
    def edit(bill_id: int, amount: str, frequency: str, next_due: str) -> None:
        assert client.put(f"/api/recurring-bills/{bill_id}", headers=bill_headers, json={"name": "Bill", "amount": amount, "frequency": frequency, "next_due": next_due}).status_code == 200

    bill_id = create_bill(bill_headers, "monthly", "2027-01-31")
    assert skip_bill(bill_headers, bill_id, "2027-01-31") == "2027-02-28"
    edit(bill_id, "12.00", "monthly", "2027-02-28")
    assert skip_bill(bill_headers, bill_id, "2027-02-28") == "2027-03-31"
    edit(bill_id, "12.00", "monthly", "2027-03-20")
    assert skip_bill(bill_headers, bill_id, "2027-03-20") == "2027-04-20"

    weekly_id = create_bill(bill_headers, "weekly", "2027-01-08")
    assert skip_bill(bill_headers, weekly_id, "2027-01-08") == "2027-01-15"
    edit(weekly_id, "10.00", "monthly", "2027-01-15")
    assert skip_bill(bill_headers, weekly_id, "2027-01-15") == "2027-02-15"


def test_startup_migration_adds_anchor_to_an_existing_table(tmp_path: Path) -> None:
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as connection:
        connection.execute(text("CREATE TABLE recurring_bills (id INTEGER PRIMARY KEY, next_due TEXT)"))
        connection.execute(text("INSERT INTO recurring_bills (next_due) VALUES ('2027-01-31')"))
    run_startup_migrations(old)
    run_startup_migrations(old)
    with old.connect() as connection:
        assert connection.execute(text("SELECT next_due, schedule_anchor FROM recurring_bills")).one() == ("2027-01-31", None)


def test_bill_saved_before_the_anchor_existed_can_still_be_moved(bill_headers: dict[str, str]) -> None:
    bill_id = create_bill(bill_headers, "monthly", "2027-01-31")
    with SessionLocal() as db:
        db.get(RecurringBill, bill_id).schedule_anchor = None
        db.commit()
    assert skip_bill(bill_headers, bill_id, "2027-01-31") == "2027-02-28"
    assert skip_bill(bill_headers, bill_id, "2027-02-28") == "2027-03-31"


def test_postpone_uses_the_requested_date(bill_headers: dict[str, str]) -> None:
    url = f"/api/recurring-bills/{create_bill(bill_headers, 'monthly', '2026-01-15')}/status"
    assert client.post(url, headers=bill_headers, json={"status": "postponed", "occurrence_on": "2026-01-15"}).status_code == 422
    postponed = client.post(url, headers=bill_headers, json={"status": "postponed", "occurrence_on": "2026-01-15", "next_due": "2026-01-22"})
    assert postponed.status_code == 200 and postponed.json()["next_due"] == "2026-01-22"


def test_export_contains_only_own_transfers() -> None:
    def register_with_transfer(email: str, amount: str, note: str) -> tuple[dict[str, str], dict[str, object]]:
        token = client.post("/api/auth/register", json={"email": email, "display_name": "Exporter", "password": "a-strong-password-123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        account_ids = [client.post("/api/accounts", headers=headers, json={"name": name, "account_type": "checking", "currency": "USD", "opening_balance": "100.00"}).json()["id"] for name in ("Checking", "Savings")]
        transfer = client.post("/api/transfers", headers=headers, json={"from_account_id": account_ids[0], "to_account_id": account_ids[1], "amount": amount, "occurred_on": "2026-09-02", "note": note})
        assert transfer.status_code == 201
        return headers, transfer.json()

    owner_headers, owner_transfer = register_with_transfer("export-owner@example.com", "10.00", "Owner savings")
    other_headers, other_transfer = register_with_transfer("export-other@example.com", "20.00", "Other savings")

    for headers, expected in ((owner_headers, owner_transfer), (other_headers, other_transfer)):
        response = client.get("/api/export", headers=headers)
        assert response.status_code == 200
        exported = response.json()["transfers"]
        assert len(exported) == 1
        for field in ("id", "from_account_id", "to_account_id", "amount", "occurred_on", "note"):
            assert exported[0][field] == expected[field]


def test_database_health_reads_the_database_and_returns_no_records() -> None:
    statements: list[str] = []

    def record(_conn, _cursor, statement, *_args) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get("/health/db")
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert any("FROM users" in statement for statement in statements)


@pytest.mark.parametrize("environment", ["development", "production"])
def test_sign_out_clears_the_cookie_with_the_settings_it_was_set_with(environment: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "environment", environment)
    monkeypatch.setattr(settings, "encryption_key", "")
    response = Response()
    attach_auth_cookie(response, "token")
    created = response.headers["set-cookie"]
    cleared = client.post("/api/auth/logout").headers["set-cookie"]

    def options(header: str) -> set[str]:
        return {part.strip().lower() for part in header.split(";")[1:] if not part.strip().lower().startswith(("expires", "max-age"))}

    assert "max-age=0" in cleared.lower()
    assert options(cleared) == options(created)
    assert ("samesite=none" in options(cleared)) == (environment == "production")
