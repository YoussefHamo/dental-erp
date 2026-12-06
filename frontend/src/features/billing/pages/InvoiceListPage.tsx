import { Link, useSearchParams } from "react-router-dom";

import { t, type MessageKey } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { useBranch } from "../../shell/branchContext";
import { useInvoices } from "../hooks";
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
  // Youssef (6 Dec): the list is the money still to collect, not every bill ever issued. A bill
  // with nothing left to collect has no work in it; it is still reachable from the patient's file
  // and from عرض الكل. The shift screen's own views (a shift's invoices, the drafts blocking a
  // close) ask a different question and keep every row they were asked for.
  const askEverything = params.get("all") === "1" || Boolean(shift) || Boolean(status);
  const q = useInvoices(current?.id, shift, status, askEverything ? 50 : 200);
  const loaded = q.data ?? [];
  const rows = askEverything ? loaded : loaded.filter((r) => Number(r.remaining) > 0);
  const hidden = loaded.length - rows.length;
  // The server answers with one page. If the page is full, older bills exist that this filter
  // never saw, and the count below would be a lie: say so instead of quietly truncating.
  const pageFull = !askEverything && loaded.length >= 200;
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
          {!shift && !status && (
            <Link className="btn btn--ghost btn--sm" to={askEverything ? "/invoices" : "/invoices?all=1"}>
              {askEverything ? t("bill.owed_only") : t("bill.show_all")}
            </Link>
          )}
          <Link className="btn btn--secondary btn--sm" to="/shift">{t("bill.nav_shift")}</Link>
          {perms.includes("invoices.write") && <Link className="btn btn--glass btn--sm" to="/invoices/new">{t("bill.new")}</Link>}
        </div>
        {!askEverything && !q.isPending && (
          <p className="caption muted" data-testid="owed-count">
            {hidden > 0
              ? t("bill.owed_count").replace("%s", String(rows.length)).replace("%d", String(hidden))
              : t("bill.owed_all")}
          </p>
        )}
        {pageFull && <p className="caption muted" data-testid="owed-page-full">{t("bill.owed_page_full")}</p>}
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
                <tr><td colSpan={7} className="muted">{askEverything ? t("bill.empty") : t("bill.empty_owed")}</td></tr>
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
