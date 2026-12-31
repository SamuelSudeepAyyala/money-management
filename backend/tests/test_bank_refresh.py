from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import create_engine, inspect, select, text

from test_bank import FakePlaid, balances, bank, client, connect, entries, ok  # noqa: F401

from app import plaid
from app.config import settings
from app.db import SessionLocal
from app.migrations import run_startup_migrations
from app.models import BankBalanceCall, BankConnection

LIVE = "/accounts/balance/get"


def live_calls(bank: FakePlaid) -> int:
    return sum(path == LIVE for path, _ in bank.calls)


def refresh() -> dict[str, Any]:
    return ok(client.post("/api/bank/refresh"))


def account(state: dict[str, Any], name: str = "Checking", connection: int = 0) -> dict[str, Any]:
    return next(item for item in state["connections"][connection]["accounts"] if item["name"] == name)


def age(value: str) -> timedelta:
    return datetime.now(timezone.utc) - datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def change(connection_id: int, **values: Any) -> None:
    with SessionLocal() as db:
        connection = db.get(BankConnection, connection_id)
        for key, value in values.items():
            setattr(connection, key, value)
        db.commit()


def end_cooldown(connection_id: int) -> None:
    change(connection_id, refresh_available_at=datetime.now(timezone.utc) - timedelta(seconds=1))


def connect_two(bank: FakePlaid) -> tuple[int, int]:
    first = connect()
    bank.accounts = [{**item, "mask": "9999"} for item in bank.accounts]
    return first["id"], connect()["id"]


def test_refresh_saves_live_balances_and_imports(bank: FakePlaid) -> None:
    connect()
    bank.updated_at = datetime.now(timezone.utc) - timedelta(hours=8)
    bank.live = {"chk": ("880.00", "900.00"), "card": ("4900.00", "75.00")}
    bank.add(bank.tx("1", "20.00"))
    state = refresh()
    assert live_calls(bank) == 1
    checking, card = account(state), account(state, "Card")
    assert (checking["available"], checking["current"]) == ("880.00", "900.00")
    assert (card["available"], card["current"]) == ("4900.00", "-75.00")  # Money owed is negative, credit left is not.
    assert age(checking["balance_at"]) < timedelta(minutes=1)
    assert balances() == {"Checking 1234": Decimal("900.00"), "Card 1234": Decimal("-75.00")}
    assert len(entries()) == 1
    body = next(body for path, body in bank.calls if path == LIVE)
    assert datetime.fromisoformat(body["options"]["min_last_updated_datetime"]) < datetime.now(timezone.utc)


def test_opening_the_page_makes_no_live_call(bank: FakePlaid) -> None:
    connection = connect()
    change(connection["id"], checked_at=None)
    ok(client.get("/api/bank"))
    ok(client.post("/api/bank/sync"))
    assert live_calls(bank) == 0


def test_cooldown_is_enforced_by_the_server(bank: FakePlaid) -> None:
    connection = connect()
    assert ok(client.get("/api/bank"))["connections"][0]["refresh_available_at"] is None
    first = refresh()["connections"][0]
    assert timedelta(minutes=-5) <= age(first["refresh_available_at"]) < timedelta(minutes=-4)
    assert not first["refreshing"]
    refresh()
    assert live_calls(bank) == 1
    end_cooldown(connection["id"])
    refresh()
    assert live_calls(bank) == 2


def test_simultaneous_requests_make_one_call_per_bank(bank: FakePlaid) -> None:
    connect_two(bank)
    bank.delay = 0.5
    with ThreadPoolExecutor(4) as pool:
        states = list(pool.map(lambda _: refresh(), range(4)))
    assert live_calls(bank) == 2
    assert any(item["refreshing"] for state in states for item in state["connections"])  # The ones that lost see it running.
    assert not any(item["refreshing"] for item in ok(client.get("/api/bank"))["connections"])


def test_abandoned_refresh_stops_showing_as_running(bank: FakePlaid) -> None:
    connection = connect()
    change(connection["id"], refresh_started_at=datetime.now(timezone.utc) - timedelta(seconds=91))
    assert not ok(client.get("/api/bank"))["connections"][0]["refreshing"]


@pytest.mark.parametrize(("code", "outcome", "counted"), [("INTERNAL_SERVER_ERROR", "failed", 1), ("UNREACHABLE", "unknown", 2)])
def test_one_failing_bank_leaves_the_other_alone(bank: FakePlaid, code: str, outcome: str, counted: int) -> None:
    _, second = connect_two(bank)
    before = account(ok(client.get("/api/bank")), connection=1)
    bank.updated_at = datetime.now(timezone.utc) - timedelta(hours=8)
    bank.live = {"chk": ("1.00", "2.00")}
    bank.fail[f"{LIVE} 2"] = code
    state = refresh()
    good, bad = state["connections"]
    assert account(state)["current"] == "2.00" and good["refresh_error"] is None
    assert account(state, connection=1) == before
    assert bad["refresh_error"] and code not in bad["refresh_error"]
    assert bad["status"] == "active"
    assert timedelta(minutes=-1) <= age(bad["refresh_available_at"]) < timedelta(0)
    assert state["live_calls_this_month"] == counted  # A timeout may still have been billed.
    with SessionLocal() as db:
        assert db.scalar(select(BankBalanceCall.outcome).where(BankBalanceCall.connection_id == second)) == outcome
    bank.fail.clear()
    end_cooldown(second)
    assert refresh()["connections"][1]["refresh_error"] is None


def test_unexpected_answer_from_one_bank_leaves_the_other_alone(bank: FakePlaid, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    connect_two(bank)

    def call(path: str, **body: Any) -> dict[str, Any]:
        if path == LIVE and body["access_token"].endswith("-1"):
            return {"private": "detail"}
        return bank(path, **body)

    monkeypatch.setattr(plaid, "call", call)
    first, second = refresh()["connections"]
    assert first["refresh_error"] and not first["refreshing"] and second["refresh_error"] is None
    assert "private" not in caplog.text


def test_sign_in_error_marks_only_that_bank(bank: FakePlaid) -> None:
    connect_two(bank)
    bank.fail[f"{LIVE} 1"] = "ITEM_LOGIN_REQUIRED"
    assert [item["status"] for item in refresh()["connections"]] == ["login_required", "active"]
    bank.calls.clear()
    with SessionLocal() as db:
        for connection in db.scalars(select(BankConnection)):
            connection.refresh_available_at = None
        db.commit()
    refresh()
    assert live_calls(bank) == 1  # A bank that needs the user is not called.


def test_plan_without_live_balances_still_updates_transactions(bank: FakePlaid) -> None:
    connect()
    bank.fail[LIVE] = "PRODUCT_NOT_ENABLED"
    bank.add(bank.tx("1", "20.00"))
    connection = refresh()["connections"][0]
    assert "Plaid plan" in connection["refresh_error"]
    assert len(entries()) == 1


@pytest.mark.parametrize(("key", "name", "live", "shown"), [
    ("chk", "Checking 1234", (None, "70.00"), (None, "70.00", "70.00")),
    ("chk", "Checking 1234", ("60.00", None), ("60.00", None, "60.00")),
    ("chk", "Checking 1234", (None, None), (None, "1000.00", "1000.00")),  # Nothing new, so the old balance stays.
    ("card", "Card 1234", ("4000.00", None), ("4000.00", None, "-50.00")),  # Credit left says nothing about the debt.
])
def test_missing_balances(bank: FakePlaid, key: str, name: str, live: tuple[str | None, str | None], shown: tuple[str | None, str | None, str]) -> None:
    connect()
    before = account(ok(client.get("/api/bank")), name.split()[0])
    bank.updated_at = datetime.now(timezone.utc) - timedelta(hours=8)
    bank.live = {key: live}
    saved = account(refresh(), name.split()[0])
    assert (saved["available"], saved["current"]) == shown[:2]
    assert balances()[name] == Decimal(shown[2])
    assert (saved["balance_at"] == before["balance_at"]) == (live == (None, None))


def test_older_cached_balance_never_replaces_a_live_one(bank: FakePlaid) -> None:
    connect()
    bank.live = {"chk": ("880.00", "900.00")}
    bank.updated_at = datetime.now(timezone.utc) - timedelta(hours=8)
    live = account(refresh())
    bank.add(bank.tx("1", "20.00"))
    ok(client.post("/api/bank/sync"))
    assert account(ok(client.get("/api/bank"))) == live
    assert balances()["Checking 1234"] == Decimal("900.00") and len(entries()) == 1
    # Plaid not saying how old its copy is must not replace it either.
    bank.fail["/item/get"] = "INTERNAL_SERVER_ERROR"
    ok(client.post("/api/bank/sync"))
    assert account(ok(client.get("/api/bank"))) == live
    bank.fail.clear()
    bank.updated_at = datetime.now(timezone.utc)
    bank.accounts[0]["balances"]["current"] = Decimal("850.00")
    ok(client.post("/api/bank/sync"))
    assert account(ok(client.get("/api/bank")))["current"] == "850.00"


def test_balance_time_is_the_banks_not_the_apps(bank: FakePlaid) -> None:
    connection = connect()
    with SessionLocal() as db:
        db.execute(text("UPDATE bank_accounts SET balance_at = NULL"))
        db.commit()
    bank.updated_at = datetime.now(timezone.utc) - timedelta(hours=8)
    state = ok(client.post("/api/bank/sync"))
    assert timedelta(hours=7) < age(account(state)["balance_at"]) < timedelta(hours=9)
    assert age(state["connections"][0]["synced_at"]) < timedelta(minutes=1)
    assert connection["id"] == state["connections"][0]["id"]


def test_calls_are_counted_after_a_bank_is_unlinked(bank: FakePlaid) -> None:
    connection = connect()
    assert refresh()["live_calls_this_month"] == 1
    assert ok(client.delete(f"/api/bank/connections/{connection['id']}"))["live_calls_this_month"] == 1
    with SessionLocal() as db:
        for call in db.scalars(select(BankBalanceCall)):
            call.called_at = datetime.now(timezone.utc) - timedelta(days=32)
        db.commit()
    assert ok(client.get("/api/bank"))["live_calls_this_month"] == 0


def test_other_users_banks_are_out_of_reach(bank: FakePlaid, monkeypatch: pytest.MonkeyPatch) -> None:
    connect()
    email = "refresh-stranger@example.com"
    token = client.post("/api/auth/register", json={"email": email, "display_name": "Other", "password": "a-strong-password-123"}).json()["access_token"]
    client.cookies.clear()
    stranger = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/bank/refresh", headers=stranger).status_code == 403
    assert client.post("/api/bank/refresh", headers={"Authorization": ""}).status_code == 401
    monkeypatch.setattr(settings, "bank_link_emails", settings.bank_link_emails + "," + email)
    state = ok(client.post("/api/bank/refresh", headers=stranger))
    assert (state["connections"], state["live_calls_this_month"]) == ([], 0)
    assert ok(client.get("/api/bank", headers=stranger))["connections"] == []
    assert live_calls(bank) == 0


def test_startup_adds_the_refresh_columns_once(tmp_path: Any) -> None:
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as connection:
        for table in ("recurring_bills", "bank_connections", "bank_accounts"):
            connection.execute(text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)"))
    run_startup_migrations(old)
    run_startup_migrations(old)
    columns = {table: {column["name"] for column in inspect(old).get_columns(table)} for table in ("bank_connections", "bank_accounts")}
    assert columns == {"bank_connections": {"id", "refresh_started_at", "refresh_available_at", "refresh_error"}, "bank_accounts": {"id", "available", "balance_at"}}
