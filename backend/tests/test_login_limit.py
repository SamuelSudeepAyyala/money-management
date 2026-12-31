from concurrent.futures import ThreadPoolExecutor

import pytest

from test_api import client

from app import login_limit
from app.db import SessionLocal
from app.models import LoginAttempt


EMAIL = "limit@example.com"
PASSWORD = "a-strong-password-123"


def sign_in(password: str, address: str = "203.0.113.1", email: str = EMAIL):
    return client.post("/api/auth/login", json={"email": email, "password": password}, headers={"CF-Connecting-IP": address})


@pytest.fixture(autouse=True)
def account():
    for email in (EMAIL, "other-limit@example.com"):
        client.post("/api/auth/register", json={"email": email, "display_name": "Limit", "password": PASSWORD})
    client.cookies.clear()
    with SessionLocal() as db:
        db.query(LoginAttempt).delete()
        db.commit()


def test_sixth_try_waits_even_with_the_right_password() -> None:
    assert [sign_in("wrong").status_code for _ in range(5)] == [401] * 5
    blocked = sign_in(PASSWORD)
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "Too many sign-in attempts. Try again in 15 minutes."
    assert 0 < int(blocked.headers["Retry-After"]) <= 900
    assert sign_in(PASSWORD, email=EMAIL.upper()).status_code == 429


def test_other_addresses_and_accounts_are_not_blocked() -> None:
    for _ in range(6):
        sign_in("wrong")
    assert sign_in(PASSWORD, address="203.0.113.2").status_code == 200
    assert sign_in(PASSWORD, email="other-limit@example.com").status_code == 200


def test_ipv6_addresses_in_one_network_share_a_limit() -> None:
    for index in range(5):
        sign_in("wrong", address=f"2001:db8::{index + 1}")
    assert sign_in(PASSWORD, address="2001:db8::ffff").status_code == 429
    assert sign_in(PASSWORD, address="2001:db8:0:1::1").status_code == 200


def test_wait_ends_on_time_and_early_retries_do_not_extend_it(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"now": 1_800_000_000}
    monkeypatch.setattr(login_limit.time, "time", lambda: clock["now"])
    for _ in range(5):
        sign_in("wrong")
    clock["now"] += 899
    assert sign_in(PASSWORD).json()["detail"].endswith("1 minute.")
    clock["now"] += 1
    assert sign_in(PASSWORD).status_code == 200


def test_successful_sign_in_resets_the_count() -> None:
    for _ in range(2):
        assert [sign_in("wrong").status_code for _ in range(4)] == [401] * 4
        assert sign_in(PASSWORD).status_code == 200


def test_parallel_guesses_cannot_pass_the_limit() -> None:
    with ThreadPoolExecutor(8) as pool:
        statuses = [reply.status_code for reply in pool.map(lambda _: sign_in("wrong"), range(16))]
    assert set(statuses) <= {401, 429}
    assert statuses.count(401) <= 5


def test_changing_address_cannot_pass_the_account_limit() -> None:
    assert [sign_in("wrong", address=f"198.51.100.{index}").status_code for index in range(20)] == [401] * 20
    blocked = sign_in(PASSWORD, address="198.51.100.200")
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["Retry-After"]) <= 900
    assert sign_in(PASSWORD, email="other-limit@example.com", address="198.51.100.200").status_code == 200


def test_one_address_cannot_use_up_the_account_limit() -> None:
    for _ in range(40):
        sign_in("wrong")
    assert sign_in(PASSWORD, address="203.0.113.2").status_code == 200


def test_signing_in_keeps_failed_tries_from_other_addresses() -> None:
    for index in range(19):
        sign_in("wrong", address=f"198.51.100.{index}")
    assert sign_in(PASSWORD).status_code == 200
    assert sign_in("wrong", address="198.51.100.19").status_code == 401
    assert sign_in(PASSWORD).status_code == 429
