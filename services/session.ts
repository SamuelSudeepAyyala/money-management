const STORAGE_KEY = "moneyflow_session_token";

// Safari blocks the backend's cookie because it is on another domain, so the token is sent as a header instead.
// The in-memory copy keeps sign-in working when the browser refuses access to localStorage.
let memoryToken: string | null = null;

export function readSessionToken(): string | null {
  try { return window.localStorage.getItem(STORAGE_KEY) ?? memoryToken; } catch { return memoryToken; }
}

export function saveSessionToken(token: string): void {
  memoryToken = token;
  try { window.localStorage.setItem(STORAGE_KEY, token); } catch { /* memoryToken is used instead */ }
}

export function clearSessionToken(): void {
  memoryToken = null;
  try { window.localStorage.removeItem(STORAGE_KEY); } catch { /* nothing was stored */ }
}
