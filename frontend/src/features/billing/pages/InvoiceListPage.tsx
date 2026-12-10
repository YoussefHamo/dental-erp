import { Link, useSearchParams } from "react-router-dom";

import { t } from "../../../i18n";
import { billStateKey } from "../billState";
import { useMe } from "../../auth/hooks";
import { useBranch } from "../../shell/branchContext";
import { LoadError } from "../../../design-system/LoadError";
import { useLoadFailure } from "../../../design-system/useLoadFailure";
import { useBranchCounters, useCurrentShift, useInvoices } from "../hooks";
import { formatEgp } from "../money";
import { PhoneDate } from "../../../design-system/PhoneDate";
import type { Counter } from "../types";

/** One page of the list. A full page means older bills exist that this screen never saw. */
const LIST_PAGE = 200;

const counterName = (c: Counter) => (c.open_shift ? `${c.name} · ${c.open_shift.user.full_name}` : c.name);

export function InvoiceListPage() {
  const { current } = useBranch();
  const me = useMe().data;
  const perms = me?.permissions ?? [];
  const [params, setParams] = useSearchParams();
  const shift = Number(params.get("shift")) || undefined;
  // The shift screen links here with status=draft when drafts are blocking the close, so the
  // cashier lands on the exact invoices that stand in the way.
  const status = params.get("status") || undefined;
  const counter = Number(params.get("counter")) || undefined;
  // Youssef (6 Dec): the list is the money still to collect, not every bill ever issued. A bill
  // with nothing left to collect has no work in it; it is still reachable from the patient's file
  // and from عرض كل الفواتير. The shift screen's own views (a shift's invoices, the drafts blocking
  // a close) ask a different question and keep every row they were asked for.
  const askEverything = params.get("all") === "1" || Boolean(shift) || Boolean(status);
  // A cashier's list is their own drawer whatever this screen asks for (MONEY-RULES 38), so the
  // switcher is not theirs to use: they get the counter's name and who is sitting there.
  const ownShift = Boolean(me?.money_own_shift);
  // The cashier's own drawer comes from their open shift, not from the counter list: two people
  // can be open on one counter, and the list only keeps the first of them.
  const myShift = useCurrentShift(ownShift ? current?.id : undefined);
  const mine = ownShift ? (myShift.data?.counter ?? null) : null;
  // A failed read of the drawer is not "nothing owed": the empty row waits for it (reviewer, 6 Dec).
  const ownLoad = useLoadFailure(myShift);
  // An empty list is two different facts: nothing is owed, or this drawer has no counter to see its
  // bills from. The second one is not the cashier's fault and must not read as the first. This is
  // needs-counter's rule, kept through the rebase rather than dropped for the newer file
  // (reviewer, 6 Dec).
  const needsCounter = Boolean(ownShift && !shift && myShift.data?.needs_counter);
  const counters = useBranchCounters(ownShift ? undefined : current?.id);
  // The server does the money filter and the counter filter: it is the one that knows which bills
  // still owe and which counter rang them up.
  // One page size for every view of this list. The owed view and عرض كل الفواتير ask the same
  // question of the same endpoint, so a smaller page on one of them would silently hide bills that
  // the other showed (reviewer, 6 Dec: 138 owing, then 50 on the all view).
  // One row more than a page is asked for, so a full page and a branch that holds exactly a page
  // are told apart: at exactly a page there are no older bills to warn about (Youssef, 6 Dec).
  const q = useInvoices(current?.id, { shift, status, unpaid: !askEverything, counter, limit: LIST_PAGE + 1 });
  const loadedRows = q.data ?? [];
  const rows = loadedRows.slice(0, LIST_PAGE);
  const pageFull = loadedRows.length > LIST_PAGE;
  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };
  const toggle = new URLSearchParams(params);
  if (askEverything) toggle.delete("all");
  else toggle.set("all", "1");
  const toggleTo = `/invoices${toggle.toString() ? `?${toggle.toString()}` : ""}`;
  return (
    <>
      <div className="card">
        <div className="card__head">
          <div className="card__title">
            {shift && status === "draft"
              ? t("bill.shift_drafts")
              : shift
                ? t("bill.shift_invoices")
                : t("bill.list")}
          </div>
          {current && !shift && (
            <span className="pill pill--neutral">{t("shell.branch_label")} {current.name_ar}</span>
          )}
          {!shift && !status && !askEverything && (
            <span className="pill pill--info">{t("bill.owed_only_active")}</span>
          )}
          <div className="spacer" />
          {!shift && !status && (
            <Link className="btn btn--secondary btn--sm" to={toggleTo}>
              {askEverything ? t("bill.owed_only") : t("bill.show_all")}
            </Link>
          )}
          <Link className="btn btn--secondary btn--sm" to="/shift">{t("bill.nav_shift")}</Link>
          {perms.includes("invoices.write") && <Link className="btn btn--glass btn--sm" to="/invoices/new">{t("bill.new")}</Link>}
        </div>
        {!shift && !status && ownShift && (
          // The list is narrowed to what this shift can act on (MONEY-RULES 38); say which drawer,
          // or the cashier reads an empty row as a missing invoice.
          <p className="caption muted" data-testid="money-scope">
            {mine ? t("bill.scope_counter").replace("%s", mine.name) : t("bill.scope_own_shift")}
          </p>
        )}
        {!shift && !status && !ownShift && (counters.data?.length ?? 0) > 0 && (
          <div className="field field--inline inv-counter">
            <label className="field__label" htmlFor="inv-counter">{t("bill.counter")}</label>
            <select
              id="inv-counter"
              className="input"
              value={counter ? String(counter) : ""}
              onChange={(e) => setParam("counter", e.target.value)}
            >
              <option value="">{t("bill.counter_all")}</option>
              {(counters.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>{counterName(c)}</option>
              ))}
            </select>
          </div>
        )}
        {q.isError && (
          // A refused list is not an empty branch: saying "nothing owes money" here would be a lie
          // the cashier could act on (found while screenshotting against the new API, 6 Dec).
          <p className="caption" role="alert" data-testid="list-error">{t("bill.err.list_failed")}</p>
        )}
        {!askEverything && !q.isPending && !q.isError && rows.length > 0 && (
          <p className="caption muted" data-testid="owed-count">
            {t("bill.owed_total").replace("%s", String(rows.length))}
          </p>
        )}
        {pageFull && (
          // A full page is not the whole set. Saying so is the only thing that stops 200 of 230
          // from reading as a settled branch (reviewer, 6 Dec).
          <p className="caption muted" data-testid="list-more">{t("bill.list_more")}</p>
        )}
        {ownLoad.failed && (
          // Not knowing the drawer is not the same as the drawer being empty, and it is the reason
          // this screen cannot answer: say it here, where the list would start (reviewer, 6 Dec).
          <div className="card__body">
            <LoadError error={ownLoad.error} message={t("bill.shift_load_error")} onRetry={() => void myShift.refetch()} small />
          </div>
        )}
        <div className="lines-scroll">
          <table className="lines money-table money-table--rows invoice-list">
            <thead><tr><th>{t("bill.number")}</th><th>{t("booking.patient")}</th><th>{t("bill.doctor")}</th><th>{t("bill.date")}</th><th className="cell-num">{t("bill.due")}</th><th className="cell-num">{t("bill.paid")}</th><th className="cell-num">{t("bill.remaining_short")}</th><th>{t("bill.status")}</th></tr></thead>
            <tbody>
              {rows.length === 0 && !q.isPending && !q.isError && !ownLoad.failed && (
                <tr><td colSpan={8} className="muted" data-testid={needsCounter ? "bill-empty-needs-counter" : "bill-empty"}>
                  {needsCounter ? t("bill.empty_needs_counter") : askEverything ? t("bill.empty") : t("bill.empty_owed")}
                </td></tr>
              )}
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><Link className="ltr num" to={`/invoices/${r.id}`}>{r.number ?? t("bill.no_number")}</Link></td>
                  <td>{r.patient.full_name} <span className="muted num ltr">{r.patient.file_number}</span></td>
                  <td>{r.doctor.full_name}</td>
                  <td><PhoneDate iso={r.invoice_date} /></td>
                  <td className="cell-num" data-label={t("bill.due")}>{formatEgp(r.total)}</td>
                  <td className="cell-num" data-label={t("bill.paid")}>{formatEgp(r.paid)}</td>
                  {/* The page is about the money still to collect, so the row says it outright
                      instead of leaving the cashier to subtract (reviewer, 6 Dec). */}
                  <td className="cell-num" data-label={t("bill.remaining_short")}>{formatEgp(r.remaining)}</td>
                  <td>{t(billStateKey(r))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
