from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import DDL, BigInteger, Boolean, Date, DateTime, ForeignKey, Numeric, String, Text, event, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .encryption import EncryptedDate, EncryptedDecimal, EncryptedString


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(EncryptedString())
    email_lookup: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    display_name: Mapped[str] = mapped_column(EncryptedString())
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    accounts: Mapped[list["Account"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    budgets: Mapped[list["Budget"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    loans: Mapped[list["Loan"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    loan_payments: Mapped[list["LoanPayment"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    recurring_bills: Mapped[list["RecurringBill"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    goals: Mapped[list["Goal"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    transfers: Mapped[list["Transfer"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(EncryptedString())
    account_type: Mapped[str] = mapped_column(EncryptedString(), default="checking")
    currency: Mapped[str] = mapped_column(EncryptedString(), default="USD")
    opening_balance: Mapped[Decimal] = mapped_column(EncryptedDecimal(), default=Decimal("0.00"))
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user: Mapped[User] = relationship(back_populates="accounts")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="account")


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    transaction_type: Mapped[str] = mapped_column(EncryptedString())
    amount: Mapped[Decimal] = mapped_column(EncryptedDecimal())
    name: Mapped[str] = mapped_column(EncryptedString())
    category: Mapped[str] = mapped_column(EncryptedString(), default="Other")
    notes: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    occurred_on: Mapped[date] = mapped_column(EncryptedDate(), default=date.today)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user: Mapped[User] = relationship(back_populates="transactions")
    account: Mapped[Account] = relationship(back_populates="transactions")


class Budget(Base):
    __tablename__ = "budgets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(EncryptedString())
    monthly_limit: Mapped[Decimal] = mapped_column(EncryptedDecimal())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user: Mapped[User] = relationship(back_populates="budgets")


class Loan(Base):
    __tablename__ = "loans"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(EncryptedString())
    remaining_balance: Mapped[Decimal] = mapped_column(EncryptedDecimal())
    minimum_payment: Mapped[Decimal] = mapped_column(EncryptedDecimal(), default=Decimal("0.00"))
    interest_rate: Mapped[Decimal] = mapped_column(EncryptedDecimal(), default=Decimal("0.000"))
    due_date: Mapped[date | None] = mapped_column(EncryptedDate(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user: Mapped[User] = relationship(back_populates="loans")
    payments: Mapped[list["LoanPayment"]] = relationship(back_populates="loan", cascade="all, delete-orphan")


class LoanPayment(Base):
    __tablename__ = "loan_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id", ondelete="CASCADE"), index=True)
    amount: Mapped[Decimal] = mapped_column(EncryptedDecimal())
    principal_amount: Mapped[Decimal] = mapped_column(EncryptedDecimal())
    interest_amount: Mapped[Decimal] = mapped_column(EncryptedDecimal(), default=Decimal("0.00"))
    paid_on: Mapped[date] = mapped_column(EncryptedDate(), default=date.today)
    note: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user: Mapped[User] = relationship(back_populates="loan_payments")
    loan: Mapped[Loan] = relationship(back_populates="payments")


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(EncryptedString())
    target_amount: Mapped[Decimal] = mapped_column(EncryptedDecimal())
    current_amount: Mapped[Decimal] = mapped_column(EncryptedDecimal(), default=Decimal("0.00"))
    target_date: Mapped[date | None] = mapped_column(EncryptedDate(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user: Mapped[User] = relationship(back_populates="goals")


class RecurringBill(Base):
    __tablename__ = "recurring_bills"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(EncryptedString())
    amount: Mapped[Decimal] = mapped_column(EncryptedDecimal())
    category: Mapped[str] = mapped_column(EncryptedString(), default="Other")
    frequency: Mapped[str] = mapped_column(EncryptedString(), default="monthly")
    next_due: Mapped[date] = mapped_column(EncryptedDate())
    # The due date the user chose. next_due can differ from it after a short month or a postponement.
    # Empty on bills saved before this column existed; those are anchored on next_due when first moved.
    schedule_anchor: Mapped[date | None] = mapped_column(EncryptedDate(), nullable=True)
    last_status: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    last_occurrence: Mapped[date | None] = mapped_column(EncryptedDate(), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user: Mapped[User] = relationship(back_populates="recurring_bills")


class Transfer(Base):
    __tablename__ = "transfers"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    from_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    to_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    amount: Mapped[Decimal] = mapped_column(EncryptedDecimal())
    occurred_on: Mapped[date] = mapped_column(EncryptedDate(), default=date.today)
    note: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user: Mapped[User] = relationship(back_populates="transfers")


class LoginAttempt(Base):
    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_key: Mapped[str] = mapped_column(String(64), index=True)
    attempted_at: Mapped[int] = mapped_column(BigInteger, index=True)


class WidgetKey(Base):
    """A read-only key for the iPhone and iPad widgets. Deleting the row cancels the key."""

    __tablename__ = "widget_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(EncryptedString())
    key_digest: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class BankConnection(Base):
    """One sign-in to a bank through Plaid. Status: linking, choose, active, login_required or error."""

    __tablename__ = "bank_connections"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    item_lookup: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    institution: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    institution_lookup: Mapped[str | None] = mapped_column(String(64), nullable=True)
    access_token: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    # Set while the user is on Plaid's sign-in page.
    link_token: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    cursor: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Live balance refresh: set while one runs, when the next is allowed, and Plaid's code if the last one failed.
    refresh_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refresh_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refresh_error: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BankAccount(Base):
    """An account at the bank. account_id is empty until the user chooses to import it."""

    __tablename__ = "bank_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("bank_connections.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), unique=True, nullable=True)
    plaid_lookup: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(EncryptedString())
    mask: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    account_type: Mapped[str] = mapped_column(EncryptedString())
    currency: Mapped[str] = mapped_column(EncryptedString())
    # The current balance, negative when money is owed. available is what can be spent, so for a card it is the credit left.
    balance: Mapped[Decimal | None] = mapped_column(EncryptedDecimal(), nullable=True)
    available: Mapped[Decimal | None] = mapped_column(EncryptedDecimal(), nullable=True)
    # When the bank gave these balances, which can be well before the app asked Plaid for them.
    balance_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BankTransaction(Base):
    """Remembers which record a bank transaction became, so it is never added twice, even after the user deletes that record."""

    __tablename__ = "bank_transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"), index=True, nullable=True)
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfers.id", ondelete="SET NULL"), index=True, nullable=True)
    plaid_lookup: Mapped[str] = mapped_column(String(64), unique=True)
    pending: Mapped[bool] = mapped_column(Boolean)
    moves_own_money: Mapped[bool] = mapped_column(Boolean)
    # What the import wrote, to tell whether the user has edited it. Empty when the record was typed by the user.
    imported_name: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    imported_category: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    transaction: Mapped[Transaction | None] = relationship()
    transfer: Mapped[Transfer | None] = relationship()


class BankBalanceCall(Base):
    """One live balance call, kept after the bank is unlinked so that the monthly cost can be checked. Outcome: success, failed or unknown."""

    __tablename__ = "bank_balance_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("bank_connections.id", ondelete="SET NULL"), index=True, nullable=True)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(10))


# The app creates these tables itself on startup, so close them to Supabase's public API at the same moment.
for table in (LoginAttempt.__table__, WidgetKey.__table__, BankConnection.__table__, BankAccount.__table__, BankTransaction.__table__, BankBalanceCall.__table__):
    event.listen(table, "after_create", DDL(f"ALTER TABLE {table.name} ENABLE ROW LEVEL SECURITY").execute_if(dialect="postgresql"))
