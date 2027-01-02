from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


EXPENSE_CATEGORIES = {"Housing", "Food & groceries", "Dining out", "Transportation", "Shopping", "Subscriptions", "Utilities", "Insurance", "Healthcare", "Education", "Personal care", "Gifts & donations", "Entertainment", "Other"}
INCOME_CATEGORIES = {"Salary", "Freelance", "Business income", "Interest", "Dividends", "Refund", "Gift", "Government benefit", "Other income"}


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: EmailStr
    display_name: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    account_type: str = Field(default="checking", max_length=40)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    opening_balance: Decimal = Field(default=Decimal("0.00"), max_digits=14, decimal_places=2)


class AccountResponse(AccountCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    is_archived: bool = False


class TransferCreate(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    occurred_on: date = date.today()
    note: str | None = Field(default=None, max_length=2000)


class TransferResponse(TransferCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class TransactionBase(BaseModel):
    account_id: int
    transaction_type: str = Field(pattern="^(expense|income)$")
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    name: str = Field(min_length=1, max_length=160)
    category: str = Field(default="Other", max_length=80)
    notes: str | None = Field(default=None, max_length=2000)
    occurred_on: date = date.today()


class TransactionCreate(TransactionBase):
    @model_validator(mode="after")
    def validate_category_for_type(self) -> "TransactionCreate":
        allowed = INCOME_CATEGORIES if self.transaction_type == "income" else EXPENSE_CATEGORIES
        if self.category not in allowed:
            raise ValueError(f"Choose a valid category for this {self.transaction_type}")
        return self


# Extends the base, not TransactionCreate: a stored category that is no longer
# offered must not stop the whole list from loading.
class TransactionResponse(TransactionBase):
    model_config = ConfigDict(from_attributes=True)
    id: int


class BudgetCreate(BaseModel):
    category: str = Field(min_length=1, max_length=80)
    monthly_limit: Decimal = Field(gt=0, max_digits=14, decimal_places=2)


class BudgetResponse(BudgetCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class LoanCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    remaining_balance: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    minimum_payment: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2)
    interest_rate: Decimal = Field(default=Decimal("0.000"), ge=0, max_digits=6, decimal_places=3)
    due_date: date | None = None


class LoanResponse(LoanCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class LoanPaymentCreate(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    principal_amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    interest_amount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2)
    paid_on: date = date.today()
    note: str | None = Field(default=None, max_length=2000)


class LoanPaymentResponse(LoanPaymentCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    loan_id: int


class GoalCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    target_amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    current_amount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2)
    target_date: date | None = None


class GoalResponse(GoalCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class RecurringBillBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    category: str = Field(default="Other", max_length=80)
    frequency: str = Field(pattern="^(weekly|monthly|yearly)$")
    next_due: date


class RecurringBillCreate(RecurringBillBase):
    @model_validator(mode="after")
    def validate_category(self) -> "RecurringBillCreate":
        # Paying a bill records an expense with the bill's category.
        if self.category not in EXPENSE_CATEGORIES:
            raise ValueError("Choose a valid category for this bill")
        return self


class RecurringBillResponse(RecurringBillBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    last_status: str | None = None
    last_occurrence: date | None = None


class RecurringBillPaymentCreate(BaseModel):
    account_id: int
    occurred_on: date = date.today()


class RecurringBillStatusCreate(BaseModel):
    status: Literal["paid", "skipped", "postponed"]
    occurrence_on: date
    # Ignored for skips: the server advances those by the bill's own frequency.
    next_due: date | None = None

    @model_validator(mode="after")
    def require_next_due_unless_skipped(self) -> "RecurringBillStatusCreate":
        if self.status != "skipped" and self.next_due is None:
            raise ValueError("next_due is required unless the bill is skipped")
        return self


class WidgetKeyCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)


class WidgetKeyResponse(WidgetKeyCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    last_used_on: date | None = None


class WidgetKeyCreated(WidgetKeyResponse):
    key: str


class WidgetCategory(BaseModel):
    name: str
    amount: Decimal


class WidgetBill(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    category: str
    amount: Decimal
    next_due: date


class WidgetTransaction(BaseModel):
    name: str
    category: str
    type: Literal["expense", "income", "transfer"]
    amount: Decimal
    date: date


class WidgetAccount(BaseModel):
    name: str
    balance: Decimal


class WidgetBudget(BaseModel):
    category: str
    limit: Decimal
    spent: Decimal | None


class WidgetGoal(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    target_amount: Decimal
    current_amount: Decimal


class WidgetLoan(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    remaining_balance: Decimal
    minimum_payment: Decimal


class WidgetBankProblem(BaseModel):
    bank: str
    problem: Literal["sign_in", "not_updating"]


class WidgetSummary(BaseModel):
    balance: Decimal
    trend: list[Decimal]
    accounts: list[WidgetAccount]
    income: Decimal
    spending: Decimal
    margin: Decimal
    savings_rate: int
    categories: list[WidgetCategory]
    budgets: list[WidgetBudget]
    bills: list[WidgetBill]
    recent: list[WidgetTransaction]
    goals: list[WidgetGoal]
    loans: list[WidgetLoan]
    bank_problems: list[WidgetBankProblem]


class BankLinkCreate(BaseModel):
    connection_id: int | None = None


class BankLinkResponse(BaseModel):
    url: str


class BankAccountChoice(BaseModel):
    id: int
    action: Literal["new", "existing", "skip"]
    account_id: int | None = None


class BankAccountChoices(BaseModel):
    choices: list[BankAccountChoice] = Field(max_length=100)


class BankAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    mask: str | None
    account_type: str
    currency: str
    account_id: int | None
    available: Decimal | None
    current: Decimal | None = Field(validation_alias="balance")
    balance_at: datetime | None


class BankConnectionResponse(BaseModel):
    id: int
    institution: str
    status: str
    synced_at: datetime | None
    refreshing: bool
    refresh_available_at: datetime | None
    refresh_error: str | None
    accounts: list[BankAccountResponse]


class BankStateResponse(BaseModel):
    available: bool
    test_mode: bool = False
    waiting: bool = False
    message: str | None = None
    live_calls_this_month: int = 0
    connections: list[BankConnectionResponse] = []
