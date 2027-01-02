import { clearSessionToken, readSessionToken, saveSessionToken } from "./session";

export type ApiUser = { id: number; email: string; display_name: string };
export type ApiAccount = { id: number; name: string; account_type: string; currency: string; opening_balance: number; is_archived?: boolean };
export type ApiTransfer = { id: number; from_account_id: number; to_account_id: number; amount: number; occurred_on: string; note?: string };
export type ApiTransaction = { id: number; account_id: number; transaction_type: "expense" | "income"; amount: number; name: string; category: string; notes?: string; occurred_on: string };
export type ApiBudget = { id: number; category: string; monthly_limit: number };
export type ApiLoan = { id: number; name: string; remaining_balance: number; minimum_payment: number; interest_rate: number; due_date?: string };
export type ApiLoanPayment = { id: number; loan_id: number; amount: number; principal_amount: number; interest_amount: number; paid_on: string; note?: string };
export type ApiRecurringBill = { id: number; name: string; amount: number; category: string; frequency: "weekly" | "monthly" | "yearly"; next_due: string; last_status?: "paid" | "skipped" | "postponed"; last_occurrence?: string };
export type FinanceExport = Record<string, unknown>;
export type ApiGoal = { id: number; name: string; target_amount: number; current_amount: number; target_date?: string };

export type ApiWidgetKey = { id: number; name: string; created_at: string; last_used_on?: string | null };

export type ApiBankAccount = { id: number; name: string; mask: string | null; account_type: string; currency: string; account_id: number | null; available: string | null; current: string | null; balance_at: string | null };
export type ApiBankConnection = { id: number; institution: string; status: "choose" | "active" | "login_required" | "error"; synced_at: string | null; refreshing: boolean; refresh_available_at: string | null; refresh_error: string | null; accounts: ApiBankAccount[] };
export type ApiBank = { available: boolean; test_mode: boolean; waiting: boolean; message: string | null; live_calls_this_month: number; connections: ApiBankConnection[] };
export type BankChoice = { id: number; action: "new" | "existing" | "skip"; account_id?: number };

export const apiBaseUrl = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");

export class SessionExpiredError extends Error { constructor() { super("Your session expired. Sign in again to continue."); } }
export class ServerUnreachableError extends Error { constructor() { super("Can't reach the server. Check your connection and try again."); } }

const expiryListeners = new Set<() => void>();
export function watchSessionExpiry(listener: () => void): () => void {
  expiryListeners.add(listener);
  return () => { expiryListeners.delete(listener); };
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = readSessionToken();
  const response = await fetch(`${apiBaseUrl}${path}`, { ...options, credentials: "include", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}), ...options.headers } }).catch(() => { throw new ServerUnreachableError(); });
  if (!response.ok) {
    // Signing in answers 401 for a wrong password, which says nothing about the session.
    if (response.status === 401 && !path.startsWith("/api/auth/")) {
      // Only end the session this request used, so a late reply can't sign out a newer one.
      if (token === readSessionToken()) { clearSessionToken(); expiryListeners.forEach(listener => listener()); }
      throw new SessionExpiredError();
    }
    if ([502, 503, 504].includes(response.status)) throw new ServerUnreachableError();
    const body = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(body?.detail || "The request could not be completed.");
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}

type AuthResult = { access_token: string; user: ApiUser };

async function startSession(path: string, body: Record<string, string>): Promise<{ user: ApiUser }> {
  const result = await request<AuthResult>(path, { method: "POST", body: JSON.stringify(body) });
  saveSessionToken(result.access_token);
  return { user: result.user };
}

export const authApi = {
  me: () => request<ApiUser>("/api/me"),
  login: (email: string, password: string) => startSession("/api/auth/login", { email, password }),
  register: (email: string, password: string, display_name: string) => startSession("/api/auth/register", { email, password, display_name }),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }).finally(clearSessionToken)
};

export const widgetApi = {
  keys: () => request<ApiWidgetKey[]>("/api/widget-keys"),
  createKey: (name: string) => request<ApiWidgetKey & { key: string }>("/api/widget-keys", { method: "POST", body: JSON.stringify({ name }) }),
  cancelKey: (id: number) => request<void>(`/api/widget-keys/${id}`, { method: "DELETE" })
};

export const bankApi = {
  read: () => request<ApiBank>("/api/bank"),
  link: (connection_id?: number) => request<{ url: string }>("/api/bank/link", { method: "POST", body: JSON.stringify({ connection_id }) }),
  finish: () => request<ApiBank>("/api/bank/finish", { method: "POST" }),
  choose: (id: number, choices: BankChoice[]) => request<ApiBank>(`/api/bank/connections/${id}/accounts`, { method: "PUT", body: JSON.stringify({ choices }) }),
  refresh: () => request<ApiBank>("/api/bank/refresh", { method: "POST" }),
  disconnect: (id: number) => request<ApiBank>(`/api/bank/connections/${id}`, { method: "DELETE" })
};

export const financeApi = {
  accounts: () => request<ApiAccount[]>("/api/accounts"),
  createAccount: (account: Omit<ApiAccount, "id">) => request<ApiAccount>("/api/accounts", { method: "POST", body: JSON.stringify(account) }),
  updateAccount: (id: string, account: Omit<ApiAccount, "id">) => request<ApiAccount>(`/api/accounts/${id}`, { method: "PUT", body: JSON.stringify(account) }),
  deleteAccount: (id: string) => request<void>(`/api/accounts/${id}`, { method: "DELETE" }),
  transfers: () => request<ApiTransfer[]>("/api/transfers"),
  createTransfer: (transfer: Omit<ApiTransfer, "id">) => request<ApiTransfer>("/api/transfers", { method: "POST", body: JSON.stringify(transfer) }),
  deleteTransfer: (id: string) => request<void>(`/api/transfers/${id}`, { method: "DELETE" }),
  recurringBills: () => request<ApiRecurringBill[]>("/api/recurring-bills"),
  createRecurringBill: (bill: Omit<ApiRecurringBill, "id">) => request<ApiRecurringBill>("/api/recurring-bills", { method: "POST", body: JSON.stringify(bill) }),
  deleteRecurringBill: (id: string) => request<void>(`/api/recurring-bills/${id}`, { method: "DELETE" }),
  updateRecurringBill: (id: string, bill: Omit<ApiRecurringBill, "id">) => request<ApiRecurringBill>(`/api/recurring-bills/${id}`, { method: "PUT", body: JSON.stringify(bill) }),
  payRecurringBill: (id: string, account_id: number, occurred_on: string) => request<ApiRecurringBill>(`/api/recurring-bills/${id}/pay`, { method: "POST", body: JSON.stringify({ account_id, occurred_on }) }),
  updateRecurringBillStatus: (id: string, status: "paid" | "skipped" | "postponed", occurrence_on: string, next_due?: string) => request<ApiRecurringBill>(`/api/recurring-bills/${id}/status`, { method: "POST", body: JSON.stringify({ status, occurrence_on, next_due }) }),
  exportFinances: () => request<FinanceExport>("/api/export"),
  transactions: () => request<ApiTransaction[]>("/api/transactions"),
  createTransaction: (transaction: Omit<ApiTransaction, "id">) => request<ApiTransaction>("/api/transactions", { method: "POST", body: JSON.stringify(transaction) }),
  deleteTransaction: (id: string) => request<void>(`/api/transactions/${id}`, { method: "DELETE" })
  ,updateTransaction: (id: string, transaction: Omit<ApiTransaction, "id">) => request<ApiTransaction>(`/api/transactions/${id}`, { method: "PUT", body: JSON.stringify(transaction) })
  ,budgets: () => request<ApiBudget[]>("/api/budgets"),
  createBudget: (budget: Omit<ApiBudget, "id">) => request<ApiBudget>("/api/budgets", { method: "POST", body: JSON.stringify(budget) }),
  deleteBudget: (id: string) => request<void>(`/api/budgets/${id}`, { method: "DELETE" }),
  updateBudget: (id: string, budget: Omit<ApiBudget, "id">) => request<ApiBudget>(`/api/budgets/${id}`, { method: "PUT", body: JSON.stringify(budget) }),
  loans: () => request<ApiLoan[]>("/api/loans"),
  createLoan: (loan: Omit<ApiLoan, "id">) => request<ApiLoan>("/api/loans", { method: "POST", body: JSON.stringify(loan) }),
  deleteLoan: (id: string) => request<void>(`/api/loans/${id}`, { method: "DELETE" }),
  updateLoan: (id: string, loan: Omit<ApiLoan, "id">) => request<ApiLoan>(`/api/loans/${id}`, { method: "PUT", body: JSON.stringify(loan) }),
  loanPayments: (loanId: string) => request<ApiLoanPayment[]>(`/api/loans/${loanId}/payments`),
  createLoanPayment: (loanId: string, payment: Omit<ApiLoanPayment, "id" | "loan_id">) => request<ApiLoanPayment>(`/api/loans/${loanId}/payments`, { method: "POST", body: JSON.stringify(payment) }),
  deleteLoanPayment: (loanId: string, paymentId: string) => request<void>(`/api/loans/${loanId}/payments/${paymentId}`, { method: "DELETE" }),
  goals: () => request<ApiGoal[]>("/api/goals"),
  createGoal: (goal: Omit<ApiGoal, "id">) => request<ApiGoal>("/api/goals", { method: "POST", body: JSON.stringify(goal) }),
  deleteGoal: (id: string) => request<void>(`/api/goals/${id}`, { method: "DELETE" }),
  updateGoal: (id: string, goal: Omit<ApiGoal, "id">) => request<ApiGoal>(`/api/goals/${id}`, { method: "PUT", body: JSON.stringify(goal) })
};
