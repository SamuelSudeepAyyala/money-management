import { currency } from "../components/moneyflow/format";
import { ApiBankAccount, ApiBankConnection } from "./api";

const MINUTE = 60_000;

export function balanceAge(value: string | null, now: number): string {
  if (!value) return "Update time unknown";
  const minutes = Math.floor((now - Date.parse(value)) / MINUTE);
  if (minutes < 1) return "Updated just now";
  const [count, unit] = minutes < 60 ? [minutes, "minute"] : minutes < 24 * 60 ? [Math.floor(minutes / 60), "hour"] : [Math.floor(minutes / (24 * 60)), "day"];
  return `Updated ${count} ${unit}${count === 1 ? "" : "s"} ago`;
}

export function balanceLines(account: Pick<ApiBankAccount, "account_type" | "available" | "current">): string[] {
  const lines = [];
  if (account.available != null) lines.push(`${currency(Number(account.available))} available${account.account_type === "credit card" ? " credit" : ""}`);
  if (account.current != null) lines.push(`${currency(Number(account.current))} current`);
  return lines;
}

/** What the Refresh button shows, or null when no bank can be refreshed. The server enforces the wait; this only displays it. */
export function refreshState(connections: ApiBankConnection[], now: number): { ready: boolean; label: string } | null {
  const banks = connections.filter(item => item.status === "active" || item.status === "error");
  if (!banks.length) return null;
  if (banks.some(item => item.refreshing)) return { ready: false, label: "Refreshing…" };
  const wait = Math.min(...banks.map(item => item.refresh_available_at ? Date.parse(item.refresh_available_at) - now : 0));
  return wait > 0 ? { ready: false, label: `Available again in ${Math.ceil(wait / MINUTE)} min` } : { ready: true, label: "Refresh balances" };
}

export function refreshNotice(connections: ApiBankConnection[]): string {
  if (connections.some(item => item.refreshing)) return "A refresh is already running";
  return connections.some(item => item.refresh_error || item.status === "login_required") ? "Some balances could not be refreshed" : "Balances refreshed";
}
