import { useCallback, useEffect, useState } from "react";
import { ApiUser, apiBaseUrl, authApi, SessionExpiredError, watchSessionExpiry } from "../services/api";
import { readSessionToken } from "../services/session";

const messageOf = (cause: unknown) => cause instanceof Error ? cause.message : "Authentication failed.";

export function useAuth() {
  const [user, setUser] = useState<ApiUser | null>(null); const [loading, setLoading] = useState(Boolean(apiBaseUrl)); const [error, setError] = useState("");
  const [unreachable, setUnreachable] = useState("");
  const [expired, setExpired] = useState(false); const [renewing, setRenewing] = useState(false); const [renewError, setRenewError] = useState("");
  // Goes up each time an expired session is renewed, so parts of the page that failed to load can try again.
  const [renewals, setRenewals] = useState(0);

  const restore = useCallback(async () => {
    if (!apiBaseUrl) return;
    const hadSession = Boolean(readSessionToken());
    setLoading(true); setUnreachable("");
    try { setUser(await authApi.me()); } catch (cause) {
      if (!(cause instanceof SessionExpiredError)) setUnreachable(messageOf(cause));
      else if (hadSession) setError(cause.message);
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { void restore(); }, [restore]);
  useEffect(() => watchSessionExpiry(() => setExpired(true)), []);

  const authenticate = useCallback(async (action: () => Promise<{ user: ApiUser }>) => { setError(""); setLoading(true); try { const result = await action(); setExpired(false); setUser(result.user); } catch (cause) { setError(messageOf(cause)); } finally { setLoading(false); } }, []);
  // Leaves "loading" alone: changing it would replace the page and lose what was typed.
  const renew = async (password: string) => {
    if (!user) return;
    setRenewing(true); setRenewError("");
    try { const result = await authApi.login(user.email, password); setUser(result.user); setExpired(false); setRenewals(count => count + 1); } catch (cause) { setRenewError(messageOf(cause)); } finally { setRenewing(false); }
  };
  const logout = useCallback(async () => {
    const reached = await authApi.logout().then(() => true, () => false);
    // Without the server the browser may keep its sign-in cookie, so don't claim a complete sign-out.
    setError(reached ? "" : "The server couldn't be reached, so sign-out may not be complete. On a shared computer, reload this page to check.");
    setRenewError(""); setExpired(false); setUser(null);
  }, []);
  return { user, loading, error, unreachable, retry: restore, expired: expired && Boolean(user), renewing, renewError, renewals, renew, login: (email: string, password: string) => authenticate(() => authApi.login(email, password)), register: (email: string, password: string, displayName: string) => authenticate(() => authApi.register(email, password, displayName)), logout };
}
