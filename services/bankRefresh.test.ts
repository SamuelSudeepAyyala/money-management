import { describe, expect, it } from "vitest";
import { ApiBankConnection } from "./api";
import { balanceAge, balanceLines, refreshNotice, refreshState } from "./bankRefresh";

const now = Date.parse("2026-12-31T12:00:00Z");
const ago = (minutes: number) => new Date(now - minutes * 60_000).toISOString();
const bank = (values: Partial<ApiBankConnection> = {}): ApiBankConnection => ({ id: 1, institution: "Bank", status: "active", synced_at: null, refreshing: false, refresh_available_at: null, refresh_error: null, accounts: [], ...values });

describe("balanceAge", () => {
  it.each([[0, "Updated just now"], [1, "Updated 1 minute ago"], [12, "Updated 12 minutes ago"], [60, "Updated 1 hour ago"], [23 * 60, "Updated 23 hours ago"], [24 * 60, "Updated 1 day ago"], [72 * 60, "Updated 3 days ago"]])("describes %i minutes", (minutes, text) => {
    expect(balanceAge(ago(minutes), now)).toBe(text);
  });

  it("copes with an unknown time and a device clock that runs slow", () => {
    expect(balanceAge(null, now)).toBe("Update time unknown");
    expect(balanceAge(ago(-2), now)).toBe("Updated just now");
  });
});

describe("balanceLines", () => {
  const account = { account_type: "checking", available: "880.00", current: "900.00" };

  it("puts the available balance first", () => {
    expect(balanceLines(account)).toEqual(["$880.00 available", "$900.00 current"]);
  });

  it("labels the only balance there is", () => {
    expect(balanceLines({ ...account, available: null })).toEqual(["$900.00 current"]);
    expect(balanceLines({ ...account, current: null })).toEqual(["$880.00 available"]);
    expect(balanceLines({ ...account, available: null, current: null })).toEqual([]);
  });

  it("keeps a zero balance and names a card's available amount as credit", () => {
    expect(balanceLines({ account_type: "credit card", available: "0.00", current: "-75.00" })).toEqual(["$0.00 available credit", "-$75.00 current"]);
  });
});

describe("refreshState", () => {
  const later = (minutes: number) => ago(-minutes);

  it("is ready while any bank can be refreshed", () => {
    expect(refreshState([bank(), bank({ refresh_available_at: later(4) })], now)).toEqual({ ready: true, label: "Refresh balances" });
    expect(refreshState([bank({ refresh_available_at: ago(1) })], now)?.ready).toBe(true);
  });

  it("shows when the first bank is available again", () => {
    expect(refreshState([bank({ refresh_available_at: later(4.2) }), bank({ refresh_available_at: later(3.5) })], now)).toEqual({ ready: false, label: "Available again in 4 min" });
    expect(refreshState([bank({ refresh_available_at: later(0.1) })], now)?.label).toBe("Available again in 1 min");
  });

  it("shows a refresh running in another tab", () => {
    expect(refreshState([bank({ refreshing: true, refresh_available_at: later(5) })], now)).toEqual({ ready: false, label: "Refreshing…" });
  });

  it("offers nothing when no bank can be refreshed", () => {
    expect(refreshState([], now)).toBeNull();
    expect(refreshState([bank({ status: "choose" }), bank({ status: "login_required" })], now)).toBeNull();
  });
});

describe("refreshNotice", () => {
  it("never claims success for a bank that failed, needs sign-in or is still running", () => {
    expect(refreshNotice([bank()])).toBe("Balances refreshed");
    expect(refreshNotice([bank(), bank({ refresh_error: "No answer" })])).toBe("Some balances could not be refreshed");
    expect(refreshNotice([bank({ status: "login_required" })])).toBe("Some balances could not be refreshed");
    expect(refreshNotice([bank({ refreshing: true })])).toBe("A refresh is already running");
  });
});
