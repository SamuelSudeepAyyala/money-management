"use client";

import { useEffect, useState } from "react";
import { useAuth } from "../../hooks/useAuth";
import { useBackendFinance } from "../../hooks/useBackendFinance";
import { apiBaseUrl, ApiRecurringBill, financeApi } from "../../services/api";
import { downloadTransactionsCsv } from "../../services/transactionExport";
import { localDateString } from "../../services/localDate";
import { dueRecurringBills } from "../../services/recurringBills";
import { Accounts } from "./Accounts";
import { AddTransactionModal } from "./AddTransactionModal";
import { BankLink } from "./BankLink";
import { AuthScreen } from "./AuthScreen";
import { DueBillPrompt } from "./DueBillPrompt";
import { Feature } from "./Feature";
import { Overview } from "./Overview";
import { PageHeading } from "./PageHeading";
import { RecurringBills } from "./RecurringBills";
import { MobileTabs, Sidebar } from "./Sidebar";
import { LoadFailed, SessionPrompt, UnreachableScreen, WaitingScreen } from "./SessionScreens";
import { Topbar } from "./Topbar";
import { Transactions } from "./Transactions";
import { Tab, Transaction } from "./types";
import { TransferModal } from "./TransferModal";
import { WidgetsModal } from "./WidgetsModal";

export function MoneyFlowWorkspace() {
  const [activeTab, setActiveTab] = useState<Tab>("Overview"); const [showTransfer, setShowTransfer] = useState(false); const [showAdd, setShowAdd] = useState(false); const [showWidgets, setShowWidgets] = useState(false); const [editingTransaction, setEditingTransaction] = useState<Transaction | null>(null); const [toast, setToast] = useState(""); const [selectedMonth, setSelectedMonth] = useState(localDateString().slice(0, 7));
  const auth = useAuth(); const backendEnabled = Boolean(apiBaseUrl && auth.user); const backendFinance = useBackendFinance(backendEnabled);
  const [dueBillQueue, setDueBillQueue] = useState<ApiRecurringBill[]>([]); const [dueBillsChecked, setDueBillsChecked] = useState(false);
  useEffect(() => { if (!auth.user) { setDueBillsChecked(false); setDueBillQueue([]); setShowWidgets(false); } }, [auth.user]);
  useEffect(() => { if (!backendEnabled || !backendFinance.loaded || dueBillsChecked) return; setDueBillQueue(dueRecurringBills(backendFinance.recurringBills, localDateString())); setDueBillsChecked(true); }, [backendEnabled, backendFinance.loaded, backendFinance.recurringBills, dueBillsChecked]);
  // Plaid's sign-in page sends the user back here with ?bank=done.
  useEffect(() => { if (new URLSearchParams(window.location.search).get("bank") !== "done") return; setActiveTab("Accounts"); window.history.replaceState(null, "", window.location.pathname); }, []);
  // A renewed session reloads the page only if the last load failed, because reloading closes open forms.
  useEffect(() => { if (auth.renewals && backendFinance.error) void backendFinance.refresh(); }, [auth.renewals]);
  const notify = (message: string) => { setToast(message); window.setTimeout(() => setToast(""), 2500); };
  if (!apiBaseUrl) return <main className="auth-shell"><section className="auth-card"><div className="brand auth-brand"><span className="brand-mark">✦</span><span>Money<span className="brand-accent">Flow</span></span></div><h1>Configuration required</h1><p className="auth-subtitle">This hosted build requires the MoneyFlow API URL. Set NEXT_PUBLIC_API_URL before running the app locally.</p></section></main>;
  if (apiBaseUrl && auth.loading) return <WaitingScreen key="session">Loading your secure session…</WaitingScreen>;
  if (auth.unreachable) return <UnreachableScreen message={auth.unreachable} onRetry={() => { void auth.retry(); }} />;
  if (apiBaseUrl && !auth.user) return <AuthScreen error={auth.error} loading={auth.loading} onLogin={auth.login} onRegister={auth.register} />;
  if (backendEnabled && backendFinance.loading) return <WaitingScreen key="finances">Loading your finances…</WaitingScreen>;
  const accounts = backendFinance.accounts; const transactions = backendFinance.transactions; const balance = backendFinance.balance;
  const addTransfer = async (event: React.FormEvent<HTMLFormElement>) => { try { await backendFinance.addTransfer(event); setShowTransfer(false); notify("Transfer recorded"); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not record transfer"); } };
  const addTransaction = async (event: React.FormEvent<HTMLFormElement>) => { try { await backendFinance.addTransaction(event); setShowAdd(false); notify("Transaction added"); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not add transaction"); } };
  const addAccount = async (event: React.FormEvent<HTMLFormElement>) => { try { await backendFinance.addAccount(event); notify("Account saved"); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not save account"); } };
  const removeTransaction = async (id: string) => { try { await backendFinance.removeTransaction(id); notify("Transaction removed"); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not remove transaction"); } };
  const editTransaction = async (event: React.FormEvent<HTMLFormElement>) => { try { if (!editingTransaction) return; await backendFinance.editTransaction(editingTransaction.id, event); setEditingTransaction(null); notify("Transaction updated"); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not update transaction"); } };
  const exportCsv = () => { downloadTransactionsCsv(transactions); notify("CSV exported"); };
  const backup = async () => { try { const data = await financeApi.exportFinances(); const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }); const url = URL.createObjectURL(blob); const link = document.createElement("a"); link.href = url; link.download = `moneyflow-backup-${localDateString()}.json`; link.click(); URL.revokeObjectURL(url); notify("Full backup downloaded."); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not download backup."); } };
  const logout = async () => { await auth.logout(); notify("You have been logged out"); };
  const dismissDueBill = () => setDueBillQueue(queue => queue.slice(1));
  const payDueBill = async (id: string, accountId: number, occurredOn: string) => { try { await backendFinance.payRecurringBillNow(id, accountId, occurredOn); notify("Payment recorded and next due date scheduled."); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not record payment."); throw cause; } };
  const content = backendFinance.error ? <LoadFailed message={backendFinance.error} onRetry={() => { void backendFinance.refresh(); }} /> : activeTab === "Overview" ? <Overview transactions={transactions} balance={balance} recurringBills={backendFinance.recurringBills} selectedMonth={selectedMonth} onMonthChange={setSelectedMonth} onViewTransactions={() => setActiveTab("Transactions")} onViewRecurringBills={() => setActiveTab("Recurring Bills")} onNotice={notify} /> : activeTab === "Transactions" ? <Transactions transactions={transactions} exportCsv={exportCsv} edit={setEditingTransaction} remove={id => { void removeTransaction(id); }} /> : activeTab === "Accounts" ? <Accounts accounts={accounts} onSubmit={addAccount} onTransfer={() => setShowTransfer(true)} onRemove={async id => { try { await backendFinance.removeAccount(id); notify("Account archived; transactions were preserved."); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not archive account."); } }}><BankLink accounts={accounts} renewals={auth.renewals} onImported={backendFinance.refresh} onNotice={notify} /></Accounts> : activeTab === "Recurring Bills" ? <RecurringBills bills={backendFinance.recurringBills} accounts={accounts} onSubmit={async event => { try { await backendFinance.addRecurringBill(event); notify("Recurring bill saved successfully."); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not save recurring bill."); } }} onRemove={async id => { try { await backendFinance.removeRecurringBill(id); notify("Recurring bill archived."); } catch (cause) { notify(cause instanceof Error ? cause.message : "Could not archive recurring bill."); } }} onUpdate={async (id, event) => { await backendFinance.updateRecurringBill(id, event); }} onPay={backendFinance.payRecurringBill} onStatus={backendFinance.updateRecurringBillStatus} onNotice={notify} /> : <Feature tab={activeTab} budgets={backendFinance.budgets} loans={backendFinance.loans} goals={backendFinance.goals} loanPayments={backendFinance.loanPayments} onAddBudget={backendFinance.addBudget} onAddLoan={backendFinance.addLoan} onAddGoal={backendFinance.addGoal} onUpdateBudget={backendFinance.updateBudget} onUpdateLoan={backendFinance.updateLoan} onUpdateGoal={backendFinance.updateGoal} onAddLoanPayment={backendFinance.addLoanPayment} onRemoveBudget={backendFinance.removeBudget} onRemoveLoan={backendFinance.removeLoan} onRemoveGoal={backendFinance.removeGoal} onRemoveLoanPayment={backendFinance.removeLoanPayment} onNotice={notify} />;
  return <main className="shell"><Sidebar activeTab={activeTab} onTabChange={setActiveTab} user={auth.user!} onProfileClick={() => notify("Use the profile menu in the top bar to sign out.")} /><section className="content"><Topbar user={auth.user!} onLogout={logout} onNotice={notify} onBackup={() => { void backup(); }} onWidgets={() => setShowWidgets(true)} /><MobileTabs activeTab={activeTab} onTabChange={setActiveTab} /><PageHeading activeTab={activeTab} displayName={auth.user!.display_name} onAddTransaction={() => setShowAdd(true)} />{content}<footer>MoneyFlow <span>·</span> Built for a clearer relationship with money</footer></section>{showAdd && <AddTransactionModal accounts={accounts} onClose={() => setShowAdd(false)} onSubmit={addTransaction} />}{editingTransaction && <AddTransactionModal accounts={accounts} initialTransaction={editingTransaction} onClose={() => setEditingTransaction(null)} onSubmit={editTransaction} />}{showTransfer && <TransferModal accounts={accounts} onClose={() => setShowTransfer(false)} onSubmit={addTransfer} />}{showWidgets && <WidgetsModal renewals={auth.renewals} onClose={() => setShowWidgets(false)} onNotice={notify} />}{dueBillQueue[0] && <DueBillPrompt key={dueBillQueue[0].id} bill={dueBillQueue[0]} accounts={accounts} onPay={payDueBill} onDismiss={dismissDueBill} />}{auth.expired && <SessionPrompt email={auth.user!.email} busy={auth.renewing} error={auth.renewError} onSignIn={password => { void auth.renew(password); }} onSignOut={() => { void logout(); }} />}{toast && <div className="toast">✓ {toast}</div>}</main>;
}
