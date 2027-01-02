import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { runWidgetScript, widgetText } from "./scriptableMock";

const KEY = "mfw_" + "a".repeat(64);
const summary = {
  balance: "4210.55", trend: ["3000.00", "3400.00", "4210.55"], accounts: [{ name: "Checking", balance: "4500.00" }, { name: "Credit card", balance: "-289.45" }],
  income: "3000.00", spending: "1200.00", margin: "1800.00", savings_rate: 60,
  categories: [{ name: "Housing", amount: "900.00" }, { name: "Dining out", amount: "300.00" }],
  budgets: [{ category: "Housing", limit: "1000.00", spent: "900.00" }, { category: "Dining out", limit: "250.00", spent: "300.00" }, { category: "Fun", limit: "50.00", spent: null }],
  bills: [{ name: "Insurance", category: "Other", amount: "80.00", next_due: "2026-10-14" }, { name: "Rent", category: "Other", amount: "900.00", next_due: "2026-10-16" }, { name: "Music", category: "Other", amount: "11.99", next_due: "2026-11-02" }],
  recent: [{ name: "Cafe", category: "Other", type: "expense", amount: "6.50", date: "2026-10-15" }, { name: "Pay", category: "Other", type: "income", amount: "3000.00", date: "2026-10-01" }, { name: "Transfer to Savings", category: "Other", type: "transfer", amount: "50.00", date: "2026-09-30" }],
  goals: [{ name: "Trip", target_amount: "1000.00", current_amount: "250.00" }], loans: [{ name: "Car", remaining_balance: "7000.00", minimum_payment: "210.00" }]
};
const empty = { ...summary, balance: "0.00", trend: ["0.00", "0.00", "0.00"], accounts: [], income: "0.00", spending: "0.00", margin: "0.00", savings_rate: 0, categories: [], budgets: [], bills: [], recent: [], goals: [], loans: [] };
const views = ["overview", "transactions", "budgets", "balances", "spending", "bills", "goals"];
const withKey = () => new Map([["moneyflow.widget.key", KEY]]);
const show = async (parameter: string, family = "medium", body: unknown = summary) => widgetText((await runWidgetScript({ family, parameter, keychain: withKey(), reply: { status: 200, body } })).widget);

beforeEach(() => { vi.useFakeTimers({ now: new Date(2026, 9, 15, 9, 30) }); });
afterEach(() => { vi.useRealTimers(); });

describe("Scriptable widget", () => {
  it.each(views.flatMap(view => ["small", "medium", "large", "extraLarge"].map(family => [view, family])))("draws %s in %s with and without records", async (view, family) => {
    for (const body of [summary, empty]) { const words = await show(view, family, body); expect(words.length).toBeGreaterThan(1); expect(words.join(" ")).not.toMatch(/NaN|undefined|null|Infinity/); }
  });
  it("asks only for the summary, with the device's date and the key in a header", async () => {
    const { requests } = await runWidgetScript({ family: "small", keychain: withKey(), reply: { status: 200, body: summary } });
    expect(requests).toEqual([{ url: "https://moneyflow-api-8ati.onrender.com/api/widget/summary?today=2026-10-15", headers: { Authorization: `Bearer ${KEY}` } }]);
  });
  it("puts the budget that is furthest over first", async () => { expect(await show("budgets")).toEqual(["Budgets", "Dining out", "$50 over", "Housing", "$100 left", "Fun", "No match"]); });
  it("says when bills are due", async () => { expect(await show("bills")).toEqual(["Next bills", "Insurance", "Overdue · $80", "Rent", "Tomorrow · $900", "Music", "Nov 2 · $12"]); });
  it("signs income and spending but not transfers", async () => { expect(await show("transactions")).toEqual(["Recent transactions", "Cafe", "-$6.50", "Pay", "+$3,000.00", "Transfer to Savings", "$50.00"]); });
  it.each([
    ["overview", ["Left over", "$1,800", "$1,200 spent"]], ["transactions", ["Latest", "-$6.50", "Cafe"]], ["budgets", ["Budget left", "$50", "1 over limit"]], ["balances", ["Total balance", "$4,211"]],
    ["spending", ["Spent", "$1,200", "Most: Housing"]], ["bills", ["Overdue", "$80", "Insurance"]], ["goals", ["Goals", "25%", "$250 saved"]]
  ])("shows one number for %s in small", async (view, words) => { expect(await show(view, "small")).toEqual(words); });
  it("shortens long names instead of squeezing the number", async () => { expect(await show("transactions", "medium", { ...summary, recent: [{ name: "The Very Long Restaurant Name Company", category: "Other", type: "expense", amount: "1234.56", date: "2026-10-15" }] })).toEqual(["Recent transactions", "The Very Long Resta…", "-$1,234.56"]); });
  it("ignores case and unknown words in the parameter", async () => { expect((await show(" Bills "))[0]).toBe("Next bills"); expect((await show("stocks"))[0]).toBe("Total balance"); });
  it("leads the overview with the balance and what the month left", async () => { expect(await show("overview")).toEqual(["Total balance", "$4,211", "+$1,800 this month"]); expect(await show("overview", "medium", { ...summary, margin: "-40.00" })).toContain("-$40 this month"); });
  it("shows the last numbers with their time when offline", async () => {
    const keychain = withKey(); await runWidgetScript({ family: "medium", keychain, reply: { status: 200, body: summary } });
    expect(widgetText((await runWidgetScript({ family: "medium", keychain })).widget)).toContain("as of 9:30 AM");
    vi.setSystemTime(new Date(2026, 9, 17));
    expect(widgetText((await runWidgetScript({ family: "medium", keychain, reply: { status: 502, body: {} } })).widget)).toContain("as of Oct 15");
  });
  it("warns when a bank needs sign-in or stopped updating, wherever its numbers show", async () => {
    const signIn = { bank: "Wells Fargo", problem: "sign_in" }; const stopped = { bank: "First National Bank", problem: "not_updating" };
    for (const view of ["overview", "transactions", "budgets", "balances", "spending"]) for (const family of ["small", "medium", "large", "extraLarge"]) expect(await show(view, family, { ...summary, bank_problems: [signIn] })).toContain("Sign in: Wells Fargo");
    expect(await show("balances", "small", { ...summary, bank_problems: [stopped] })).toContain("Not updating: First N…");
    expect(await show("balances", "small", { ...summary, bank_problems: [stopped, signIn] })).toContain("2 banks need attention");
  });
  it("leaves the bank warning out of views that no bank feeds", async () => { for (const view of ["bills", "goals"]) expect(await show(view, "small", { ...summary, bank_problems: [{ bank: "Chase", problem: "sign_in" }] })).toEqual(await show(view, "small")); });
  it("keeps the bank warning when offline", async () => {
    const keychain = withKey(); await runWidgetScript({ family: "small", keychain, reply: { status: 200, body: { ...summary, bank_problems: [{ bank: "Chase", problem: "sign_in" }] } } });
    expect(widgetText((await runWidgetScript({ family: "small", keychain })).widget)).toContain("Sign in: Chase");
  });
  it("forgets saved numbers when the key was cancelled", async () => {
    const keychain = withKey(); await runWidgetScript({ family: "small", keychain, reply: { status: 200, body: summary } });
    const { widget } = await runWidgetScript({ family: "small", keychain, reply: { status: 401, body: {} } });
    expect(widgetText(widget).join(" ")).toContain("cancelled"); expect([...keychain.keys()]).toEqual(["moneyflow.widget.key"]);
  });
  it("saves a key only after MoneyFlow accepts it", async () => {
    expect((await runWidgetScript({ typedKey: ` ${KEY}\n`, reply: { status: 200, body: summary } })).keychain.get("moneyflow.widget.key")).toBe(KEY);
    for (const attempt of [{ typedKey: "hello" }, { typedKey: KEY }, { typedKey: KEY, reply: { status: 401, body: {} } }]) expect((await runWidgetScript(attempt)).keychain.size).toBe(0);
  });
});
