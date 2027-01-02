import { FormEvent, useEffect, useState } from "react";
import { ApiWidgetKey, widgetApi } from "../../services/api";

const scriptUrl = "moneyflow-widget.js";
const messageOf = (cause: unknown) => cause instanceof Error ? cause.message : "Something went wrong. Try again.";

export function WidgetsModal({ renewals, onClose, onNotice }: { renewals: number; onClose: () => void; onNotice: (message: string) => void }) {
  const [keys, setKeys] = useState<ApiWidgetKey[]>([]); const [script, setScript] = useState(""); const [newKey, setNewKey] = useState(""); const [error, setError] = useState(""); const [busy, setBusy] = useState(true);
  useEffect(() => {
    setError("");
    widgetApi.keys().then(setKeys).catch(cause => setError(messageOf(cause))).finally(() => setBusy(false));
    // Loaded ahead of time because Safari only allows copying directly inside a tap.
    fetch(scriptUrl).then(response => { if (!response.ok) throw new Error(); return response.text(); }).then(setScript).catch(() => setError("Could not load the widget script. Reload the page and try again."));
  }, [renewals]);
  const copy = async (value: string, label: string) => { try { await navigator.clipboard.writeText(value); onNotice(`${label} copied`); } catch { setError(`Could not copy the ${label.toLowerCase()}. Allow clipboard access and try again.`); } };
  const run = async (action: () => Promise<void>) => { setBusy(true); setError(""); try { await action(); } catch (cause) { setError(messageOf(cause)); } finally { setBusy(false); } };
  const create = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); const form = event.currentTarget; void run(async () => { const { key, ...saved } = await widgetApi.createKey(String(new FormData(form).get("name"))); setNewKey(key); setKeys(current => [...current, saved]); form.reset(); }); };
  const cancel = (item: ApiWidgetKey) => { if (window.confirm(`Cancel the key for ${item.name}? Its widgets will stop working.`)) void run(async () => { await widgetApi.cancelKey(item.id); setKeys(current => current.filter(key => key.id !== item.id)); setNewKey(""); }); };
  return <div className="modal-backdrop" onClick={onClose}><section className="modal widgets-modal" role="dialog" aria-modal="true" aria-label="iPhone and iPad widgets" onClick={event => event.stopPropagation()}>
    <div className="modal-heading"><div><p className="eyebrow">HOME SCREEN</p><h2>iPhone & iPad widgets</h2></div><button type="button" className="close-button" onClick={onClose} aria-label="Close">×</button></div>
    <ol className="widget-steps">
      <li>Install the free <a href="https://apps.apple.com/app/scriptable/id1405459188" target="_blank" rel="noreferrer">Scriptable</a> app.</li>
      <li>Copy the script, then paste it into a new script in Scriptable.<button type="button" className="secondary-button" disabled={!script} onClick={() => { void copy(script, "Script"); }}>Copy script</button></li>
      <li>Create a key for this device. Run the script in Scriptable and paste the key.<form className="widget-key-form" onSubmit={create} aria-busy={busy}><input name="name" aria-label="Device name" placeholder="e.g. iPhone" maxLength={60} required /><button className="primary-button" type="submit" disabled={busy}>Create key</button></form></li>
      <li>Add a Scriptable widget to your Home Screen, edit it and choose the script. For its Parameter, type what to show: overview, transactions, budgets, balances, spending, bills or goals.</li>
    </ol>
    {newKey && <div className="widget-new-key" role="status"><strong>Copy this key now</strong><p>It won&apos;t be shown again. Don&apos;t share it: anyone who has it can see your balances and transactions.</p><code>{newKey}</code><button type="button" className="secondary-button" onClick={() => { void copy(newKey, "Key"); }}>Copy key</button></div>}
    {error && <div className="auth-error" role="alert">{error}</div>}
    <h3>Your keys</h3><p className="form-hint">Keys can only read your widget numbers. They can&apos;t change anything.</p>
    {keys.length ? keys.map(item => <div className="feature-record" key={item.id}><span><strong>{item.name}</strong><small>{item.last_used_on ? `Last used ${item.last_used_on}` : "Not used yet"}</small></span><button type="button" className="text-button" disabled={busy} onClick={() => cancel(item)}>Cancel key</button></div>) : !busy && <div className="empty-state">No keys yet.</div>}
  </section></div>;
}
