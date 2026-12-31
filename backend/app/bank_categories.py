"""Plaid's categories as MoneyFlow categories. The longest matching start wins."""

EXPENSES = {
    "FOOD_AND_DRINK": "Dining out",
    "FOOD_AND_DRINK_GROCERIES": "Food & groceries",
    "GENERAL_MERCHANDISE": "Shopping",
    "TRANSPORTATION": "Transportation",
    "TRAVEL": "Transportation",
    "TRAVEL_LODGING": "Other",
    "ENTERTAINMENT": "Entertainment",
    "ENTERTAINMENT_MUSIC_AND_AUDIO": "Subscriptions",
    "ENTERTAINMENT_TV_AND_MOVIES": "Subscriptions",
    "RENT_AND_UTILITIES": "Utilities",
    "RENT_AND_UTILITIES_RENT": "Housing",
    "HOME_IMPROVEMENT": "Housing",
    "MEDICAL": "Healthcare",
    "PERSONAL_CARE": "Personal care",
    "GENERAL_SERVICES_AUTOMOTIVE": "Transportation",
    "GENERAL_SERVICES_EDUCATION": "Education",
    "GENERAL_SERVICES_INSURANCE": "Insurance",
    "GOVERNMENT_AND_NON_PROFIT_DONATIONS": "Gifts & donations",
    "LOAN_PAYMENTS_CAR_PAYMENT": "Transportation",
    "LOAN_PAYMENTS_MORTGAGE_PAYMENT": "Housing",
}
INCOME = {
    "INCOME": "Other income",
    "INCOME_WAGES": "Salary",
    "INCOME_SALARY": "Salary",
    "INCOME_DIVIDENDS": "Dividends",
    "INCOME_INTEREST_EARNED": "Interest",
    "INCOME_TAX_REFUND": "Refund",
    "INCOME_UNEMPLOYMENT": "Government benefit",
    "TRANSFER_IN": "Other income",
    "LOAN": "Other income",
    "BANK_FEES": "Refund",
}


def category_for(primary: str, detailed: str, is_income: bool) -> str:
    code = detailed or primary
    table = INCOME if is_income else EXPENSES
    matches = [start for start in table if code == start or code.startswith(start + "_")]
    if matches:
        return table[max(matches, key=len)]
    # Money back from a shop, restaurant and so on.
    return ("Refund" if any(code.startswith(start) for start in EXPENSES) else "Other income") if is_income else "Other"


def moves_own_money(primary: str, detailed: str) -> bool:
    """True for transfers and card payments, which can be one half of a move between two of the user's accounts."""
    return primary.startswith("TRANSFER_") or "CREDIT_CARD_PAYMENT" in detailed
