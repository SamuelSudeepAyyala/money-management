import { ApiBankConnection } from "../../services/api";
import { balanceAge, balanceLines } from "../../services/bankRefresh";

export const bankAccountLabel = (item: { name: string; mask: string | null }) => item.mask ? `${item.name} ••${item.mask}` : item.name;

export function BankBalances({ connection, refreshing, now }: { connection: ApiBankConnection; refreshing: boolean; now: number }) {
  return <>
    {connection.refresh_error && <p className="bank-warning">{connection.refresh_error}</p>}
    <ul className={`bank-balances${refreshing ? " refreshing" : ""}`}>{connection.accounts.map(account => { const [first, second] = balanceLines(account); return <li key={account.id}><span>{bankAccountLabel(account)}{account.account_id === null && " (not imported)"}<small>{refreshing ? "Refreshing…" : balanceAge(account.balance_at, now)}</small></span><span className="bank-amounts"><b>{first || "No balance yet"}</b>{second && <small>{second}</small>}</span></li>; })}</ul>
  </>;
}
