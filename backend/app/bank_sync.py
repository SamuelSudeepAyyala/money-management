import logging
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from . import plaid
from .bank_categories import category_for, moves_own_money
from .db import SessionLocal
from .encryption import lookup_digest
from .models import Account, BankAccount, BankConnection, BankTransaction, Transaction, Transfer, User


MATCH_DAYS = 5
STALE_AFTER = timedelta(hours=6)
CATCH_UP_AFTER = timedelta(hours=20)
CATCH_UP_RETRY = timedelta(minutes=20)
logger = logging.getLogger(__name__)


def utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)  # SQLite drops the time zone


def lock_user(db: Session, user_id: int) -> None:
    """One bank change at a time per user, so two updates can't import the same transaction."""
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def save_accounts(db: Session, connection: BankConnection, accounts: list[dict[str, Any]]) -> dict[str, BankAccount]:
    known = {item.plaid_lookup: item for item in db.scalars(select(BankAccount).where(BankAccount.connection_id == connection.id))}
    for item in accounts:
        # Loans are tracked on MoneyFlow's own Loans page.
        if item["type"] == "loan":
            continue
        balances = item["balances"]
        lookup = lookup_digest(item["account_id"])
        saved = known.get(lookup)
        if not saved:
            saved = known[lookup] = BankAccount(connection_id=connection.id, plaid_lookup=lookup)
            db.add(saved)
        saved.name = item["name"]
        saved.mask = item.get("mask")
        kinds = {"credit": "credit card", "investment": "investment", "brokerage": "investment"}
        saved.account_type = kinds.get(item["type"]) or ("savings" if item.get("subtype") in {"savings", "cd", "money market", "hsa"} else "checking")
        saved.currency = balances.get("iso_currency_code") or "USD"
        amount = balances.get("current") if balances.get("current") is not None else balances.get("available")
        if amount is not None:
            amount = Decimal(amount).quantize(Decimal("0.01"))
            saved.balance = -amount if item["type"] == "credit" else amount
    return known


def nearest(items: Iterable[Any], day: date, matches: Callable[[Any], bool]) -> Any | None:
    close = [item for item in items if abs((item.occurred_on - day).days) <= MATCH_DAYS and matches(item)]
    return min(close, key=lambda item: abs((item.occurred_on - day).days), default=None)


class Importer:
    """Applies bank updates to one user's transactions and transfers."""

    def __init__(self, db: Session, user_id: int) -> None:
        self.db = db
        self.user_id = user_id
        self.transactions = set(db.scalars(select(Transaction).where(Transaction.user_id == user_id)))
        self.transfers = set(db.scalars(select(Transfer).where(Transfer.user_id == user_id)))
        self.links = {link.plaid_lookup: link for link in db.scalars(select(BankTransaction).where(BankTransaction.user_id == user_id))}

    def record(self, link: BankTransaction, **values: Any) -> None:
        link.transaction = Transaction(user_id=self.user_id, **values)
        self.db.add(link.transaction)
        self.transactions.add(link.transaction)

    def discard(self, item: Transaction | Transfer) -> None:
        (self.transactions if isinstance(item, Transaction) else self.transfers).discard(item)
        self.db.delete(item)

    def save(self, account: Account, item: dict[str, Any]) -> None:
        amount = Decimal(item["amount"])
        if not amount:
            return
        kind = "expense" if amount > 0 else "income"  # Plaid's amounts are positive when money leaves the account.
        amount = abs(amount)
        day = date.fromisoformat(item.get("authorized_date") or item["date"])
        codes = item.get("personal_finance_category") or {}
        primary, detailed = codes.get("primary") or "", codes.get("detailed") or ""
        name = (item.get("merchant_name") or item["name"]).strip()[:160] or "Bank transaction"
        category = category_for(primary, detailed, kind == "income")

        lookup = lookup_digest(item["transaction_id"])
        link = self.links.get(lookup)
        if not link and item.get("pending_transaction_id"):
            # A pending payment that has now cleared keeps its record, and so any edits.
            link = self.links.pop(lookup_digest(item["pending_transaction_id"]), None)
            if link:
                link.plaid_lookup = lookup
                self.links[lookup] = link
        if link:
            link.pending = item["pending"]
            link.moves_own_money = moves_own_money(primary, detailed)
            saved = link.transaction
            if saved:
                saved.amount, saved.transaction_type = amount, kind
                if link.imported_name is not None:
                    saved.occurred_on = day
                    if (saved.name, saved.category) == (link.imported_name, link.imported_category):
                        saved.name, saved.category = name, category
            if link.imported_name is not None:
                link.imported_name, link.imported_category = name, category
            return

        link = self.links[lookup] = BankTransaction(user_id=self.user_id, account_id=account.id, plaid_lookup=lookup, pending=item["pending"], moves_own_money=moves_own_money(primary, detailed))
        self.db.add(link)
        # Entries the user already typed are matched, not added again.
        taken = {id(other.transfer) for other in self.links.values() if other.transfer and other.account_id == account.id}
        link.transfer = nearest(self.transfers, day, lambda other: id(other) not in taken and other.amount == amount and (other.from_account_id if kind == "expense" else other.to_account_id) == account.id)
        if link.transfer:
            return
        used = {id(other.transaction) for other in self.links.values() if other.transaction}
        link.transaction = nearest(self.transactions, day, lambda other: id(other) not in used and (other.account_id, other.transaction_type, other.amount) == (account.id, kind, amount))
        if link.transaction:
            return
        link.imported_name, link.imported_category = name, category
        self.record(link, account_id=account.id, transaction_type=kind, amount=amount, name=name, category=category, occurred_on=day)

    def pair_transfers(self) -> None:
        """Turn money that left one linked account and reached another into a transfer, so it isn't counted as spending and income."""
        halves = [link for link in self.links.values() if link.moves_own_money and not link.pending and link.transaction and link.transaction.name == link.imported_name]
        incoming = {id(link.transaction): link for link in halves if link.transaction.transaction_type == "income"}
        for sent in sorted((link for link in halves if link.transaction.transaction_type == "expense"), key=lambda link: link.transaction.occurred_on):
            paid = sent.transaction
            match = nearest([link.transaction for link in incoming.values()], paid.occurred_on, lambda other: other.amount == paid.amount and other.account_id != paid.account_id)
            if not match:
                continue
            received = incoming.pop(id(match))
            transfer = Transfer(user_id=self.user_id, from_account_id=paid.account_id, to_account_id=match.account_id, amount=paid.amount, occurred_on=paid.occurred_on)
            self.db.add(transfer)
            self.transfers.add(transfer)
            for link in (sent, received):
                old, link.transaction, link.transfer = link.transaction, None, transfer
                self.discard(old)

    def remove(self, plaid_id: str) -> None:
        link = self.links.pop(lookup_digest(plaid_id), None)
        if not link:
            return
        # Anything the user typed stays.
        if link.imported_name is not None and link.transaction:
            self.discard(link.transaction)
        elif link.imported_name is not None and link.transfer:
            transfer = link.transfer
            other = next((item for item in self.links.values() if item.transfer is transfer), None)
            if other:
                other.transfer = None
                self.record(other, account_id=other.account_id, transaction_type="expense" if other.account_id == transfer.from_account_id else "income", amount=transfer.amount, name=other.imported_name, category=other.imported_category, occurred_on=transfer.occurred_on)
            self.discard(transfer)
        self.db.delete(link)

    def match_balance(self, account: Account, balance: Decimal) -> None:
        """Set the opening balance so that the account shows exactly what the bank says."""
        total = sum((item.amount if item.transaction_type == "income" else -item.amount for item in self.transactions if item.account_id == account.id), Decimal("0.00"))
        total += sum((item.amount * ((item.to_account_id == account.id) - (item.from_account_id == account.id)) for item in self.transfers), Decimal("0.00"))
        account.opening_balance = balance - total


def sync_connection(db: Session, connection: BankConnection) -> None:
    if not connection.access_token or connection.status == "choose":
        return
    token, cursor = connection.access_token, connection.cursor
    db.commit()  # Hold no database connection while waiting for Plaid.
    now = datetime.now(timezone.utc)
    try:
        accounts = plaid.call("/accounts/get", access_token=token)["accounts"]
        changed, removed, next_cursor = plaid.transaction_updates(token, cursor)
    except plaid.PlaidError as error:
        logger.warning("Bank update failed: %s", error.code)
        connection.status = "login_required" if error.code == "ITEM_LOGIN_REQUIRED" else "error"
        connection.checked_at = now
        db.commit()
        return

    lock_user(db, connection.user_id)
    current = db.scalar(select(BankConnection).where(BankConnection.id == connection.id).execution_options(populate_existing=True))
    if not current or current.cursor != cursor:
        db.commit()  # Disconnected, or another update got here first.
        return
    linked = save_accounts(db, current, accounts)
    active = {account.id: account for account in db.scalars(select(Account).where(Account.user_id == current.user_id, Account.is_archived.is_(False)))}
    importer = Importer(db, current.user_id)
    for item in sorted(changed, key=lambda item: item["date"]):
        bank_account = linked.get(lookup_digest(item["account_id"]))
        if bank_account and bank_account.account_id in active:
            importer.save(active[bank_account.account_id], item)
    for plaid_id in removed:
        importer.remove(plaid_id)
    db.flush()
    importer.pair_transfers()
    for bank_account in linked.values():
        if bank_account.account_id in active and bank_account.balance is not None:
            importer.match_balance(active[bank_account.account_id], bank_account.balance)
    current.cursor = next_cursor or None
    current.status = "active"
    current.checked_at = current.synced_at = now
    db.commit()


def sync_in_background(connection_id: int) -> None:
    with SessionLocal() as db:
        connection = db.get(BankConnection, connection_id)
        if connection:
            sync_connection(db, connection)


def stale_connections(db: Session, user_id: int) -> list[int]:
    """Connections to check again, in case Plaid's message about new transactions never arrived."""
    oldest = datetime.now(timezone.utc) - STALE_AFTER
    connections = db.scalars(select(BankConnection).where(BankConnection.user_id == user_id, BankConnection.status.in_(["active", "error"]))).all()
    return [item.id for item in connections if not item.checked_at or utc(item.checked_at) < oldest]


def claim_overdue_connections(db: Session) -> list[int]:
    """Every user's banks with no successful update lately. Each is marked as checked, so a repeated call finds nothing to do."""
    now = datetime.now(timezone.utc)
    claimed = db.scalars(
        update(BankConnection)
        .where(
            BankConnection.status.in_(["active", "error"]),
            or_(BankConnection.synced_at.is_(None), BankConnection.synced_at < now - CATCH_UP_AFTER),
            or_(BankConnection.checked_at.is_(None), BankConnection.checked_at < now - CATCH_UP_RETRY),
        )
        .values(checked_at=now)
        .returning(BankConnection.id)
        .execution_options(synchronize_session=False)
    ).all()
    db.commit()
    return sorted(claimed)


def catch_up(connection_ids: list[int]) -> None:
    for connection_id in connection_ids:
        try:
            sync_in_background(connection_id)
        except Exception as error:  # One bank must not stop the rest. The message could hold bank data, so log only its type.
            logger.error("Bank catch-up failed: %s", type(error).__name__)
