import { Link, useSearchParams } from "react-router-dom";

import { t, type MessageKey } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { useBranch } from "../../shell/branchContext";
import { useCurrentShift, useInvoices } from "../hooks";
import { formatEgp } from "../money";
import { shortDate } from "../../../lib/format";

export function InvoiceListPage() {
  const { current } = useBranch();
  const me = useMe().data;
  const perms = me?.permissions ?? [];
  const [params] = useSearchParams();
  const shift = Number(params.get("shift")) || undefined;
  // The shift screen links here with status=draft when drafts are blocking the close, so the
  // cashier lands on the exact invoices that stand in the way.
  const status = params.get("status") || undefined;
  const q = useInvoices(current?.id, shift, status);
  const rows = q.data ?? [];
  const own = useCurrentShift(current?.id);
  // An empty list is two different facts: nothing is owed, or this drawer has no counter to see
  // its bills from. The second one is not the cashier's fault and must not read as the first
  // (reviewer, 6 Dec).
  const needsCounter = Boolean(me?.money_own_shift && !shift && own.data?.needs_counter);
  return (
    <main className="page">
      <div className="card">
        <div className="card__head">
          <div className="card__title">
            {shift && status === "draft"
              ? t("bill.shift_drafts")
              : shift
                ? t("bill.shift_invoices")
                : t("bill.list")}
          </div>
          <div className="spacer" />
          <Link className="btn btn--secondary btn--sm" to="/shift">{t("bill.nav_shift")}</Link>
          {perms.includes("invoices.write") && <Link className="btn btn--glass btn--sm" to="/invoices/new">{t("bill.new")}</Link>}
        </div>
        {me?.money_own_shift && !shift && (
          // The list is narrowed to what this shift can act on (MONEY-RULES 38); say so, or the
          // cashier reads an empty row as a missing invoice.
          <p className="caption muted" data-testid="money-scope">{t("bill.scope_own_shift")}</p>
        )}
        <div className="lines-scroll">
          <table className="lines">
            <thead><tr><th>{t("bill.number")}</th><th>{t("booking.patient")}</th><th>{t("bill.doctor")}</th><th>{t("bill.date")}</th><th className="cell-num">{t("bill.due")}</th><th className="cell-num">{t("bill.paid")}</th><th>{t("bill.status")}</th></tr></thead>
            <tbody>
              {rows.length === 0 && !q.isPending && (
                <tr><td colSpan={7} className="muted" data-testid={needsCounter ? "bill-empty-needs-counter" : "bill-empty"}>
                  {needsCounter ? t("bill.empty_needs_counter") : t("bill.empty")}
                </td></tr>
              )}
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><Link className="ltr num" to={`/invoices/${r.id}`}>{r.number ?? t("bill.no_number")}</Link></td>
                  <td>{r.patient.full_name} <span className="muted num ltr">{r.patient.file_number}</span></td>
                  <td>{r.doctor.full_name}</td>
                  <td><span className="date">{shortDate(r.invoice_date)}</span></td>
                  <td className="cell-num">{formatEgp(r.total)}</td>
                  <td className="cell-num">{formatEgp(r.paid)}</td>
                  <td>{t((r.status === "draft" ? "bill.status.draft" : r.status === "void" ? "bill.status.void" : `bill.state.${r.paid_state}`) as MessageKey)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}
