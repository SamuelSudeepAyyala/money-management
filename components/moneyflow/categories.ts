// Keep in step with EXPENSE_CATEGORIES and INCOME_CATEGORIES in backend/app/schemas.py.
export const expenseCategories = ["Housing", "Food & groceries", "Dining out", "Transportation", "Shopping", "Subscriptions", "Utilities", "Insurance", "Healthcare", "Education", "Personal care", "Gifts & donations", "Entertainment", "Other"];
export const incomeCategories = ["Salary", "Freelance", "Business income", "Interest", "Dividends", "Refund", "Gift", "Government benefit", "Other income"];
// Paying a bill records an expense, so every bill category must also be an expense category.
export const billCategories = ["Housing", "Insurance", "Subscriptions", "Utilities", "Other"];
