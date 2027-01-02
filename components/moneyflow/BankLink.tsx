import { FormEvent, useEffect, useState } from "react";
import { ApiBank, ApiBankConnection, BankChoice, bankApi } from "../../services/api";
import { refreshNotice, refreshState } from "../../services/bankRefresh";
import { BankBalances, bankAccountLabel as label } from "./BankBalances";
import { Account } from "./types";

const messageOf = (cause: unknown) => cause instanceof Error ? cause.message : "Something went wrong. Try again.";
const lastUpdate = (value: string | null) => value ? `Transactions checked ${new Date(value).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}` : "Transactions not checked yet";

function ChooseAccounts({ connection, accounts, testMode, busy, onSubmit }: { connection: ApiBankConnection; accounts: Account[]; testMode: boolean; busy: boolean; onSubmit: (choices: BankChoice[]) => void }) {
  const open = connection.accounts.filter(item => item.account_id === null);
  const submit = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); const data = new FormData(event.currentTarget); onSubmit(open.map(item => { const value = String(data.get(String(item.id))); return value === "new" || value === "skip" ? { id: item.id, action: value } : { id: item.id, action: "existing", account_id: Number(value) }; })); };
  // With accounts already in MoneyFlow there is no safe default: adding the same account twice would double the balance.
  const existing = testMode ? [] : accounts;
  return <form className="bank-choose" onSubmit={submit}><p>Where should each account go?{existing.length > 0 && " If you already track one here, choose it so it isn't counted twice. Its balance will change to match the bank."}</p>{open.map(item => <label key={item.id}>{label(item)}<select name={String(item.id)} defaultValue={existing.length ? "" : "new"} required>{existing.length > 0 && <option value="" disabled>Choose…</option>}<option value="new">Add as a new account</option>{existing.map(account => <option key={account.id} value={account.id}>Use {account.name}</option>)}<option value="skip">Don&apos;t import</option></select></label>)}<button className="primary-button full" type="submit" disabled={busy}>{busy ? "Importing…" : "Start importing"}</button></form>;
}

export function BankLink({ accounts, renewals, onImported, onNotice }: { accounts: Account[]; renewals: number; onImported: () => Promise<void>; onNotice: (message: string) => void }) {
  const [bank, setBank] = useState<ApiBank | null>(null); const [error, setError] = useState(""); const [busy, setBusy] = useState(false); const [refreshing, setRefreshing] = useState(false); const [now, setNow] = useState(() => Date.now());
  const run = async (action: () => Promise<void>) => { setBusy(true); setError(""); try { await action(); } catch (cause) { setError(messageOf(cause)); } finally { setBusy(false); } };
  const show = (result: ApiBank) => { setBank(result); if (result.message) setError(result.message); };
  useEffect(() => { void run(async () => { const result = await bankApi.read(); setBank(result); if (result.waiting) show(await bankApi.finish()); }); }, [renewals]);
  // Keeps "Updated 12 minutes ago" and the wait on the Refresh button current.
  useEffect(() => { const timer = window.setInterval(() => setNow(Date.now()), 10_000); return () => window.clearInterval(timer); }, []);
  // A refresh started in another tab: look at the saved result until it is done. The server stops reporting it after 90 seconds.
  const runningElsewhere = !busy && Boolean(bank?.connections.some(item => item.refreshing));
  useEffect(() => { if (!runningElsewhere) return; const timer = window.setInterval(() => { void bankApi.read().then(async result => { setNow(Date.now()); setBank(result); if (!result.connections.some(item => item.refreshing)) await onImported(); }).catch(() => undefined); }, 3000); return () => window.clearInterval(timer); }, [runningElsewhere, onImported]);
  if (!bank?.available) return null;
  const button = refreshState(bank.connections, now);
  const refresh = () => { void run(async () => { setRefreshing(true); try { const result = await bankApi.refresh(); setNow(Date.now()); show(result); onNotice(refreshNotice(result.connections)); await onImported(); } finally { setRefreshing(false); } }); };
  const signIn = (id?: number) => { void run(async () => { window.location.assign((await bankApi.link(id)).url); }); };
  const change = (action: () => Promise<ApiBank>, notice: string) => { void run(async () => { const result = await action(); show(result); onNotice(result.connections.some(item => item.status === "error") ? "The bank could not be reached. It will be tried again." : notice); await onImported(); }); };
  const disconnect = (item: ApiBankConnection) => { const kept = bank.test_mode ? "The test accounts and their transactions will be deleted." : "Your accounts and transactions stay in MoneyFlow, but stop updating. Linking it again may use up another of your Plaid connections."; if (window.confirm(`Disconnect ${item.institution}? ${kept}`)) change(() => bankApi.disconnect(item.id), "Bank disconnected"); };
  return <section className="panel bank-panel" aria-busy={busy}><div className="panel-heading"><div><h2>Linked banks</h2><p>New transactions and balances arrive by themselves</p></div>{button && <button type="button" className="text-button" disabled={busy || !button.ready} onClick={refresh}>{refreshing ? "Refreshing…" : button.label}</button>}</div>
    {bank.test_mode && <p className="bank-note">Test mode: only Plaid&apos;s fake banks work. Their data goes into separate accounts named &quot;Test&quot;.</p>}
    {error && <div className="auth-error" role="alert">{error}</div>}
    {bank.connections.map(item => <div className="bank-connection" key={item.id}><div className="bank-title"><span><strong>{item.institution}</strong><small>{item.status === "choose" ? "Choose what to import" : lastUpdate(item.synced_at)}</small></span><button type="button" className="text-button" disabled={busy} onClick={() => disconnect(item)}>Disconnect</button></div>
      {item.status === "login_required" && <p className="bank-warning">Your bank wants you to sign in again. <button type="button" className="text-button" disabled={busy} onClick={() => signIn(item.id)}>Sign in</button></p>}
      {item.status === "error" && <p className="bank-warning">The last update failed. It will be tried again.</p>}
      {item.status === "choose" ? <ChooseAccounts connection={item} accounts={accounts} testMode={bank.test_mode} busy={busy} onSubmit={choices => change(() => bankApi.choose(item.id, choices), "Bank linked. Older transactions can take a few minutes.")} /> : <BankBalances connection={item} refreshing={item.refreshing || (refreshing && (item.status === "active" || item.status === "error"))} now={now} />}
    </div>)}
    <button type="button" className={bank.connections.length ? "secondary-button" : "primary-button full"} disabled={busy} onClick={() => signIn()}>{bank.connections.length ? "Link another bank" : "Link bank"}</button>
    {button && <p className="bank-hint">Live balance checks this month: {bank.live_calls_this_month ?? 0}. Plaid may charge for each one.</p>}
    <p className="bank-hint">You sign in on Plaid&apos;s secure page. MoneyFlow never sees your bank password.</p>
  </section>;
}
