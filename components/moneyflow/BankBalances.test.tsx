import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ApiBankConnection } from "../../services/api";
import { BankBalances } from "./BankBalances";

const now = Date.parse("2026-12-31T12:00:00Z");
const account = { id: 1, name: "Checking", mask: "1234", account_type: "checking", currency: "USD", account_id: 7, available: "880.00", current: "900.00", balance_at: "2026-12-31T11:48:00Z" };
const bank: ApiBankConnection = { id: 1, institution: "Bank", status: "active", synced_at: null, refreshing: false, refresh_available_at: null, refresh_error: null, accounts: [account, { ...account, id: 2, name: "Old", account_id: null, available: null }] };
const render = (values: Partial<ApiBankConnection> = {}, busy = false) => renderToStaticMarkup(<BankBalances connection={{ ...bank, ...values }} refreshing={busy} now={now} />);

describe("BankBalances", () => {
  it("shows both balances and their age for each account", () => {
    const html = render();
    expect(html).toContain("Checking ••1234");
    expect(html.indexOf("$880.00 available")).toBeLessThan(html.indexOf("$900.00 current"));
    expect(html).toContain("Updated 12 minutes ago");
    expect(html).toContain("Old ••1234 (not imported)");
  });

  it("keeps the saved balances on screen while refreshing", () => {
    const html = render({}, true);
    expect(html).toContain("$880.00 available");
    expect(html).toContain("Refreshing");
  });

  it("shows a failed bank's reason next to its saved balance", () => {
    const html = render({ refresh_error: "The bank did not answer in time." });
    expect(html).toContain("The bank did not answer in time.");
    expect(html).toContain("$900.00 current");
  });
});
