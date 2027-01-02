import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { authApi, financeApi, ServerUnreachableError, SessionExpiredError, watchSessionExpiry } from "./api";
import { clearSessionToken, readSessionToken } from "./session";

const user = { id: 1, email: "sam@example.com", display_name: "Sam" };
const reply = (status: number, body: unknown = {}) => ({ ok: status < 400, status, json: async () => body });
const sentToken = (call: number) => (fetchMock.mock.calls[call][1].headers as Record<string, string>).Authorization;
const fetchMock = vi.fn();

function createStorage() {
  const items = new Map<string, string>();
  return { getItem: (key: string) => items.get(key) ?? null, setItem: (key: string, value: string) => { items.set(key, value); }, removeItem: (key: string) => { items.delete(key); } };
}

const blockedStorage = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); }, removeItem: () => { throw new Error("blocked"); } };

describe("session token", () => {
  beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("window", { localStorage: createStorage() }); });
  afterEach(() => { clearSessionToken(); vi.unstubAllGlobals(); });

  it.each([["allowed", createStorage()], ["blocked", blockedStorage]])("sends the token after sign-in when storage is %s", async (_, localStorage) => {
    vi.stubGlobal("window", { localStorage });
    fetchMock.mockResolvedValueOnce(reply(200, { access_token: "one", user })).mockResolvedValueOnce(reply(200, user));
    await authApi.login("sam@example.com", "a-strong-password");
    await authApi.me();
    expect(sentToken(0)).toBeUndefined();
    expect(sentToken(1)).toBe("Bearer one");
  });

  it("forgets the token when the backend rejects it", async () => {
    fetchMock.mockResolvedValueOnce(reply(200, { access_token: "one", user })).mockResolvedValueOnce(reply(401));
    await authApi.login("sam@example.com", "a-strong-password");
    await expect(authApi.me()).rejects.toThrow();
    expect(readSessionToken()).toBeNull();
  });

  it("keeps a newer token when an older request is rejected late", async () => {
    let rejectOld = (_: unknown) => {};
    fetchMock.mockResolvedValueOnce(reply(200, { access_token: "old", user })).mockReturnValueOnce(new Promise(resolve => { rejectOld = resolve; })).mockResolvedValueOnce(reply(200, { access_token: "new", user }));
    await authApi.login("sam@example.com", "a-strong-password");
    const late = authApi.me();
    await authApi.login("sam@example.com", "a-strong-password");
    rejectOld(reply(401));
    await expect(late).rejects.toThrow();
    expect(readSessionToken()).toBe("new");
  });

  it("forgets the token on sign-out even when the backend is unreachable", async () => {
    fetchMock.mockResolvedValueOnce(reply(200, { access_token: "one", user })).mockRejectedValueOnce(new Error("offline"));
    await authApi.login("sam@example.com", "a-strong-password");
    await expect(authApi.logout()).rejects.toThrow("Can't reach the server");
    expect(readSessionToken()).toBeNull();
  });

  it("reports an expired session once when several requests fail together", async () => {
    const expired = vi.fn(); const stop = watchSessionExpiry(expired);
    fetchMock.mockResolvedValueOnce(reply(200, { access_token: "one", user })).mockResolvedValue(reply(401));
    await authApi.login("sam@example.com", "a-strong-password");
    const results = await Promise.allSettled([financeApi.accounts(), financeApi.goals(), financeApi.loans()]);
    stop();
    expect(results.every(result => result.status === "rejected" && result.reason instanceof SessionExpiredError)).toBe(true);
    expect(expired).toHaveBeenCalledTimes(1);
  });

  it("does not treat a wrong password as an expired session", async () => {
    const expired = vi.fn(); const stop = watchSessionExpiry(expired);
    fetchMock.mockResolvedValueOnce(reply(401, { detail: "Invalid email or password" }));
    await expect(authApi.login("sam@example.com", "wrong")).rejects.toThrow("Invalid email or password");
    stop();
    expect(expired).not.toHaveBeenCalled();
  });

  it.each([["the connection fails", () => fetchMock.mockRejectedValueOnce(new TypeError("Load failed"))], ["the host answers 502", () => fetchMock.mockResolvedValueOnce(reply(502))]])("keeps the session when %s", async (_, fail) => {
    fetchMock.mockResolvedValueOnce(reply(200, { access_token: "one", user }));
    await authApi.login("sam@example.com", "a-strong-password");
    fail();
    await expect(authApi.me()).rejects.toBeInstanceOf(ServerUnreachableError);
    expect(readSessionToken()).toBe("one");
  });

  it("ends the session here when another tab signs out", async () => {
    fetchMock.mockResolvedValueOnce(reply(200, { access_token: "one", user }));
    await authApi.login("sam@example.com", "a-strong-password");
    window.localStorage.removeItem("moneyflow_session_token");
    expect(readSessionToken()).toBeNull();
  });
});
