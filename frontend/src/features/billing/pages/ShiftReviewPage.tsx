import { DateField } from "../../../design-system/DateField";
import { useState } from "react";
import { Link } from "react-router-dom";

import { t } from "../../../i18n";
import { clockFromIso } from "../../../lib/clock";
import { shortDate } from "../../../lib/format";
import { Dialog } from "../../appointments/components/Dialog";
import { useMe } from "../../auth/hooks";
import { useBranch } from "../../shell/branchContext";
import { CloseDrawer } from "../components/CloseDrawer";
import { useShifts } from "../hooks";
import { formatEgp, toPiasters } from "../money";
import { LoadError } from "../../../design-system/LoadError";
import { useLoadFailure } from "../../../design-system/useLoadFailure";
import type { Shift } from "../types";

export type ShiftState = "open" | "pending" | "reviewed";

const STATE_PILL: Record<ShiftState, string> = {
  open: "pill pill--neutral",
  pending: "pill pill--postponed",
  reviewed: "pill pill--done",
};

/** A shortfall is red, a surplus is green, and a matching drawer is left plain. */
export function varianceClass(variance: string | null): string {
  if (!variance) return "";
  const pt = toPiasters(variance);
  if (pt < 0) return "variance--short";
  return pt > 0 ? "variance--over" : "";
}

function signed(v: string): string {
  return toPiasters(v) > 0 ? `+${formatEgp(v)}` : formatEgp(v);
}

function isoDay(offsetDays = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function ShiftReviewPage() {
  const { current } = useBranch();
  // This screen's own picker starts on the shell's branch and follows it: a pick made here for a
  // look at another branch must not outlive a change of the shell's branch.
  // The pick is remembered with the branch it was made in, so a pick for another branch cannot
  // outlive a change of the shell's branch - derived, not reset by an effect that renders twice.
  const [pick, setPick] = useState<{ branch: number; forBranch: number | undefined } | null>(null);
  const branch = pick && pick.forBranch === current?.id ? pick.branch : undefined;
  const [from, setFrom] = useState(isoDay(-6));
  const [to, setTo] = useState(isoDay(0));
  const [state, setState] = useState<"" | "pending" | "reviewed">("");
  // The drawer a manager is closing for someone else, if any. The same CloseDrawer the cashier
  // uses, in a dialog on the row that was clicked (Main, 6 Dec).
  const [closing, setClosing] = useState<Shift | null>(null);
  const me = useMe().data;
  // The server says who may close a drawer that still has unpaid patients. Read from the shift's
  // payload first, /auth/me/ second, never from a role code.
  const mayClose = (row: Shift) => Boolean(row.can_override_close ?? me?.can_override_close);
  const { branches } = useBranch();
  const chosen = branch ?? current?.id;
  const q = useShifts({ branch: chosen, date_from: from, date_to: to, state: state || undefined });
  const fail = useLoadFailure(q);
  const rows = q.data?.results ?? [];
  const unreviewed = q.data?.unreviewed_in_range ?? 0;
  const older = (q.data?.unreviewed ?? 0) - unreviewed;

  return (
    <main className="page">
      <div className="card">
        <div className="card__head">
          <div className="card__title">{t("shift.review.title")}</div>
          <div className="spacer" />
          <Link className="btn btn--secondary btn--sm" to="/shift">{t("shift.title")}</Link>
        </div>

        <div className="filters">
          <label className="field field--inline">
            <span className="field__label">{t("shift.review.branch")}</span>
            <select
              className="input"
              value={chosen ?? ""}
              onChange={(e) => setPick({ branch: Number(e.target.value), forBranch: current?.id })}
            >
              {branches.map((b) => (
                <option key={b.id} value={b.id}>{b.code}</option>
              ))}
            </select>
          </label>
          <label className="field field--inline">
            <span className="field__label">{t("shift.review.from")}</span>
            <DateField label={t("shift.review.from")} value={from} onChange={setFrom} />
          </label>
          <label className="field field--inline">
            <span className="field__label">{t("shift.review.to")}</span>
            <DateField label={t("shift.review.to")} value={to} onChange={setTo} />
          </label>
          <div className="filters__states" role="group" aria-label={t("shift.review.state")}>
            {([["", "shift.review.all"], ["pending", "shift.review.state.pending"], ["reviewed", "shift.review.state.reviewed"]] as const).map(
              ([value, key]) => (
                <button
                  key={key}
                  className={`btn btn--sm ${state === value ? "btn--glass" : "btn--ghost"}`}
                  type="button"
                  aria-pressed={state === value}
                  onClick={() => setState(value)}
                >
                  {t(key)}
                </button>
              ),
            )}
          </div>
        </div>

        <p className="caption" role="status" data-testid="unreviewed">
          {/* "nothing waiting for review" is a claim about the list, and a failed read cannot make it. */}
          {fail.failed
            ? t("shift.review.load_error")
            : unreviewed > 0
              ? `${unreviewed} ${t("shift.review.pending_count")}`
              : t("shift.review.none_pending")}
          {older > 0 && (
            <>
              {" "}
              <button
                className="btn btn--link"
                type="button"
                data-testid="older-pending"
                onClick={() => {
                  setFrom("2020-01-01");
                  setState("pending");
                }}
              >
                {`${t("shift.review.older_and")} ${older} ${t("shift.review.older_pending")}`}
              </button>
            </>
          )}
        </p>

        <div className="lines-scroll">

          <table className="lines money-table money-table--rows shift-list">
            <thead>
              <tr>
                <th>{t("shift.review.business_date")}</th>
                <th>{t("shift.review.branch")}</th>
                <th>{t("shift.review.opened_by")}</th>
                <th>{t("shift.review.closed_by")}</th>
                <th className="cell-num">{t("shift.expected")}</th>
                <th className="cell-num">{t("shift.counted")}</th>
                <th className="cell-num">{t("shift.variance")}</th>
                <th>{t("shift.review.state")}</th>
                <th>{t("shift.review.action")}</th>
              </tr>
            </thead>
            <tbody>
              {fail.failed && (
                <tr><td colSpan={9}>
                  <LoadError error={fail.error} message={t("shift.review.load_error")} onRetry={() => void q.refetch()} small />
                </td></tr>
              )}
              {/* "nothing waiting for review" must not stand in for "we could not load" (Main, 6 Dec). */}
              {rows.length === 0 && !q.isPending && !fail.failed && (
                <tr><td colSpan={9} className="muted">{t("shift.review.empty")}</td></tr>
              )}
              {rows.map((s) => (
                <tr key={s.id}>
                  <td>
                    <Link className="date" to={`/shift/review/${s.id}`}>{shortDate(s.business_date)}</Link>
                  </td>
                  <td>{s.branch.code}</td>
                  <td>{s.cashier.full_name}</td>
                  <td>
                    {s.closed_by?.full_name ?? "—"}
                    {s.closed_at && <><br /><span className="caption num">{clockFromIso(s.closed_at)}</span></>}
                  </td>
                  <td className="cell-num" data-label={t("shift.expected")}>{formatEgp(s.expected_cash)}</td>
                  <td className="cell-num" data-label={t("shift.counted")}>{s.counted_cash ? formatEgp(s.counted_cash) : "—"}</td>
                  <td className={`cell-num ${varianceClass(s.variance)}`} data-label={t("shift.variance")}>
                    <span className="num" dir="ltr">{s.variance ? signed(s.variance) : "—"}</span>
                  </td>
                  <td>
                    <span className={STATE_PILL[s.review_state]}>{t(`shift.review.state.${s.review_state}`)}</span>
                  </td>
                  <td>
                    {s.is_open && mayClose(s) && (
                      <button
                        className="btn btn--secondary btn--sm"
                        type="button"
                        data-testid={`close-row-${s.id}`}
                        onClick={() => setClosing(s)}
                      >{t("shift.close_other")}</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

        </div>
      </div>

      {closing && (
        <Dialog
          title={t(closing.cashier.id === me?.id ? "shift.close_own_title" : "shift.close_other_title")}
          onClose={() => setClosing(null)}
        >
          <p className="caption muted">
            {closing.cashier.full_name}
            {closing.counter ? ` · ${closing.counter.name}` : ""} ·{" "}
            {t(closing.cashier.id === me?.id ? "shift.close_own_hint" : "shift.close_other_hint")}
          </p>
          <CloseDrawer shift={closing} onClosed={() => setClosing(null)} />
        </Dialog>
      )}
    </main>
  );
}
