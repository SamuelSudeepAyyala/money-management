import pytest
from sqlalchemy import text

from test_api import client

from app.db import engine


TODAY = "2026-10-15"
SUMMARY = f"/api/widget/summary?today={TODAY}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def owner(request: pytest.FixtureRequest) -> dict[str, str]:
    email = f"{request.node.name.replace('_', '-')[:50]}@example.com"
    token = client.post("/api/auth/register", json={"email": email, "display_name": "Widget", "password": "a-strong-password-123"}).json()["access_token"]
    client.cookies.clear()
    return bearer(token)


def new_key(headers: dict[str, str], name: str = "iPhone") -> dict:
    response = client.post("/api/widget-keys", headers=headers, json={"name": name})
    assert response.status_code == 201
    return response.json()


def test_summary_adds_up(owner: dict[str, str]) -> None:
    def add(path: str, **body: object) -> int:
        response = client.post(path, headers=owner, json=body)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    checking = add("/api/accounts", name="Checking", opening_balance="100.00")
    savings = add("/api/accounts", name="Savings", opening_balance="50.00")
    closed = add("/api/accounts", name="Closed", opening_balance="999.00")

    def spend(kind: str, amount: str, name: str, category: str, day: str, account: int = checking) -> None:
        add("/api/transactions", account_id=account, transaction_type=kind, amount=amount, name=name, category=category, occurred_on=day)

    spend("income", "1000.00", "Pay", "Salary", "2026-10-01")
    spend("expense", "300.00", "Rent", "Housing", "2026-10-02")
    spend("expense", "45.00", "Dinner", "Dining out", "2026-10-03")
    spend("expense", "30.00", "Bus", "Transportation", "2026-10-04", closed)
    spend("expense", "20.00", "Last month", "Shopping", "2026-09-30")
    add("/api/transfers", from_account_id=checking, to_account_id=savings, amount="25.00", occurred_on="2026-10-05")
    add("/api/transfers", from_account_id=closed, to_account_id=savings, amount="10.00", occurred_on="2026-09-05")
    client.delete(f"/api/accounts/{closed}", headers=owner)
    for day in ("2026-11-20", "2026-10-10", "2026-10-20", "2026-12-01"):
        add("/api/recurring-bills", name=f"Bill {day}", amount="9.99", category="Subscriptions", frequency="monthly", next_due=day)

    for category in (" dining OUT ", "Utilities", "Fun money"):
        add("/api/budgets", category=category, monthly_limit="40.00")
    add("/api/goals", name="Trip", target_amount="500.00", current_amount="125.00")
    add("/api/loans", name="Car", remaining_balance="900.00", minimum_payment="50.00")

    summary = client.get(SUMMARY, headers=bearer(new_key(owner)["key"])).json()
    assert summary["accounts"] == [{"name": "Checking", "balance": "710.00"}, {"name": "Savings", "balance": "85.00"}]
    assert [item["spent"] for item in summary["budgets"]] == ["45.00", "0.00", None]
    assert summary["goals"] == [{"name": "Trip", "target_amount": "500.00", "current_amount": "125.00"}]
    assert summary["loans"] == [{"name": "Car", "remaining_balance": "900.00", "minimum_payment": "50.00"}]
    assert summary["balance"] == "795.00"
    trend = [float(value) for value in summary["trend"]]
    assert len(trend) == 30
    # Sep 16 to 29, Sep 30, Oct 1, Oct 2, then Oct 3 to 15. The archived account's spending and transfers inside one's own accounts change nothing.
    assert trend == [160.0] * 14 + [140.0, 1140.0, 840.0] + [795.0] * 13
    assert (summary["income"], summary["spending"], summary["margin"], summary["savings_rate"]) == ("1000.00", "375.00", "625.00", 63)
    assert summary["categories"] == [{"name": "Housing", "amount": "300.00"}, {"name": "Dining out", "amount": "45.00"}, {"name": "Transportation", "amount": "30.00"}]
    assert [bill["next_due"] for bill in summary["bills"]] == ["2026-10-10", "2026-10-20", "2026-11-20", "2026-12-01"]
    assert [item["name"] for item in summary["recent"]] == ["Transfer to Savings", "Bus", "Dinner", "Rent", "Pay", "Last month", "Transfer to Savings"]


def test_empty_account_and_overspent_month(owner: dict[str, str]) -> None:
    headers = bearer(new_key(owner)["key"])
    empty = client.get(SUMMARY, headers=headers).json()
    assert (empty["balance"], empty["margin"], empty["savings_rate"], empty["bills"], empty["recent"]) == ("0.00", "0.00", 0, [], [])
    account = client.post("/api/accounts", headers=owner, json={"name": "Checking"}).json()["id"]
    for kind, amount, category in (("income", "10.00", "Salary"), ("expense", "30.00", "Shopping")):
        client.post("/api/transactions", headers=owner, json={"account_id": account, "transaction_type": kind, "amount": amount, "name": "Item", "category": category, "occurred_on": TODAY})
    over = client.get(SUMMARY, headers=headers).json()
    assert (over["margin"], over["savings_rate"]) == ("-20.00", 0)


def test_entries_dated_ahead_count_as_today(owner: dict[str, str]) -> None:
    account = client.post("/api/accounts", headers=owner, json={"name": "Checking", "opening_balance": "100.00"}).json()["id"]
    client.post("/api/transactions", headers=owner, json={"account_id": account, "transaction_type": "expense", "amount": "40.00", "name": "Later", "category": "Shopping", "occurred_on": "2026-10-20"})
    summary = client.get(SUMMARY, headers=bearer(new_key(owner)["key"])).json()
    assert [float(value) for value in summary["trend"]] == [100.0] * 29 + [float(summary["balance"])]


def test_widget_key_only_reads_the_summary(owner: dict[str, str]) -> None:
    headers = bearer(new_key(owner)["key"])
    assert client.get(SUMMARY, headers=headers).status_code == 200
    for path in ("/api/me", "/api/export", "/api/accounts", "/api/transactions", "/api/widget-keys"):
        assert client.get(path, headers=headers).status_code == 401
    assert client.post("/api/widget-keys", headers=headers, json={"name": "More"}).status_code == 401
    assert client.post(SUMMARY, headers=headers).status_code == 405


def test_summary_refuses_everything_but_a_widget_key(owner: dict[str, str]) -> None:
    assert client.get(SUMMARY).status_code == 401
    assert client.get(SUMMARY, headers=owner).status_code == 401
    assert client.get(SUMMARY, headers=bearer("mfw_" + "0" * 64)).status_code == 401


def test_cancelled_key_stops_working_and_others_stay(owner: dict[str, str]) -> None:
    phone, tablet = new_key(owner), new_key(owner, "iPad")
    stranger = client.post("/api/auth/register", json={"email": "stranger-widget@example.com", "display_name": "S", "password": "a-strong-password-123"}).json()["access_token"]
    client.cookies.clear()
    assert client.get("/api/widget-keys", headers=bearer(stranger)).json() == []
    assert client.delete(f"/api/widget-keys/{phone['id']}", headers=bearer(stranger)).status_code == 404
    assert client.delete(f"/api/widget-keys/{phone['id']}", headers=owner).status_code == 204
    assert client.get(SUMMARY, headers=bearer(phone["key"])).status_code == 401
    assert client.get(SUMMARY, headers=bearer(tablet["key"])).status_code == 200


def test_key_is_shown_once_and_never_stored(owner: dict[str, str]) -> None:
    created = new_key(owner)
    listed = client.get("/api/widget-keys", headers=owner).json()
    assert [item["name"] for item in listed] == ["iPhone"]
    assert "key" not in listed[0] and listed[0]["last_used_on"] is None
    with engine.connect() as connection:
        row = connection.execute(text("SELECT * FROM widget_keys WHERE id = :id"), {"id": created["id"]}).one()
    assert created["key"] not in str(tuple(row)) and row.name.startswith("v1:")
    client.get(SUMMARY, headers=bearer(created["key"]))
    assert client.get("/api/widget-keys", headers=owner).json()[0]["last_used_on"] is not None


def test_number_of_keys_is_limited(owner: dict[str, str]) -> None:
    for index in range(10):
        new_key(owner, f"Device {index}")
    assert client.post("/api/widget-keys", headers=owner, json={"name": "One more"}).status_code == 409
