import { FormEvent, ReactNode, useEffect, useState } from "react";

const SLOW_AFTER_MS = 5000;

export function WaitingScreen({ children }: { children: ReactNode }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => { const timer = window.setTimeout(() => setSlow(true), SLOW_AFTER_MS); return () => window.clearTimeout(timer); }, []);
  return <main className="auth-shell"><div className="session-wait" role="status"><p>{children}</p>{slow && <p className="auth-subtitle">The server may be waking up. This can take a minute.</p>}</div></main>;
}

export function LoadFailed({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <div className="auth-error load-failed" role="alert"><span>{message}</span><button type="button" className="secondary-button" onClick={onRetry}>Try again</button></div>;
}

export function UnreachableScreen({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <main className="auth-shell"><section className="auth-card"><h1>Can&apos;t open MoneyFlow</h1><LoadFailed message={message} onRetry={onRetry} /></section></main>;
}

/** Shown over the page, so a half-filled form underneath keeps what was typed. */
export function SessionPrompt({ email, busy, error, onSignIn, onSignOut }: { email: string; busy: boolean; error: string; onSignIn: (password: string) => void; onSignOut: () => void }) {
  const submit = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); onSignIn(String(new FormData(event.currentTarget).get("password"))); };
  return <div className="modal-backdrop session-backdrop"><section className="modal" role="dialog" aria-modal="true" aria-label="Sign in again"><div className="modal-heading"><div><p className="eyebrow">SESSION EXPIRED</p><h2>Sign in again</h2></div></div><p className="due-bill-copy">Your session expired. Anything you typed on this page is still here.</p><form onSubmit={submit}><label>Email<input name="email" type="email" value={email} autoComplete="username" readOnly /></label><label>Password<input name="password" type="password" autoComplete="current-password" autoFocus required /></label>{error && <p className="auth-error" role="alert">{error}</p>}<button className="primary-button full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button></form><button type="button" className="auth-switch" disabled={busy} onClick={onSignOut}>Sign out instead</button></section></div>;
}
