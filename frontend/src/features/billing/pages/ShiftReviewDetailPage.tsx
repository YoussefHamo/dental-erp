import { shortDate } from "../../../lib/format";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { t, type MessageKey } from "../../../i18n";
import { Dialog } from "../../appointments/components/Dialog";
import { useMe } from "../../auth/hooks";
import { billError } from "../errors";
import { CloseDrawer } from "../components/CloseDrawer";
import { cairoStamp } from "../format";
import { useReviewShift, useShift } from "../hooks";
import { formatEgp, fromPiasters, toPiasters } from "../money";
import { METHODS } from "../types";
import { varianceClass } from "./ShiftReviewPage";

export function ShiftReviewDetailPage() {
  const { id } = useParams();
  const shiftId = Number(id);
  const q = useShift(shiftId);
  const me = useMe().data;
  const perms = me?.permissions ?? [];
  const review = useReviewShift();
  const [open, setOpen] = useState(false);
  // Closing this drawer for the cashier it belongs to, from the shift's own page.
  const [closing, setClosing] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const s = q.data;

  if (q.isPending) return <main className="page" role="status">{t("common.loading")}</main>;
  if (q.isError || !s) {
    return (
      <main className="page">
        <p className="field__error" role="alert">{t("shift.review.load_error")}</p>
      </main>
    );
  }

  const variancePt = s.variance ? toPiasters(s.variance) : 0;
  const needsNote = variancePt !== 0;
  const canReview = perms.includes("shifts.review") && s.review_state === "pending";
  // From the shift's payload first, /auth/me/ second: the server decides, never a role code.
  const canOverride = Boolean(s.can_override_close ?? me?.can_override_close);
  const shown = variancePt > 0 ? `+${formatEgp(s.variance as string)}` : formatEgp(s.variance ?? "0.00");
  // The table answers what each method collected. Its footer is the column's own total, and the
  // drawer is the summary line beside it: float plus the cash row.
  const columnTotalPt = METHODS.reduce(
    (sum, m) => sum + toPiasters(s.by_method[m].net) + toPiasters(s.by_method[m].deposits ?? "0.00"),
    0,
  );

  const submit = () => {
    if (needsNote && !note.trim()) {
      setError(t("shift.review.note_required"));
      return;
    }
    setError("");
    review.mutate(
      { id: s.id, note },
      { onSuccess: () => setOpen(false), onError: (e) => setError(billError(e)) },
    );
  };

  return (
    <main className="page">
      <div className="card">
        <div className="card__head">
          <div className="card__title">
            {t("shift.review.detail_title")} · {shortDate(s.business_date)} · {s.branch.code}
          </div>
          <div className="spacer" />
          <Link className="btn btn--secondary btn--sm" to="/shift/review">{t("shift.review.back")}</Link>
        </div>

        <div className="pay__body">
          <div className="pay__col">
            <div className="totals__row"><span>{t("shift.cashier")}</span><span className="v">{s.cashier.full_name}</span></div>
            <div className="totals__row"><span>{t("shift.review.closed_by")}</span><span className="v">{s.closed_by?.full_name ?? "—"}</span></div>
            <div className="totals__row"><span>{t("shift.review.opened_at")}</span><span className="v num">{cairoStamp(s.opened_at)}</span></div>
            <div className="totals__row"><span>{t("shift.review.closed_at")}</span><span className="v num">{s.closed_at ? cairoStamp(s.closed_at) : "—"}</span></div>
            <div className="totals__row"><span>{t("shift.float")}</span><span className="v">{formatEgp(s.opening_float)}</span></div>
            <div className="totals__row"><span>{t("shift.cash_collected")}</span><span className="v">{formatEgp(s.cash_collected)}</span></div>
            <div className="totals__row"><span>{t("shift.cash_refunded")}</span><span className="v">{formatEgp(s.cash_refunded)}</span></div>
            <div className="totals__row"><span>{t("shift.cash_deposits")}</span><span className="v" data-testid="cash-deposits">{formatEgp(s.cash_deposits ?? "0.00")}</span></div>
            <div className="totals__row totals__row--due"><span>{t("shift.expected")}</span><span className="v" data-testid="expected">{formatEgp(s.expected_cash)}</span></div>
            <div className="totals__row"><span>{t("shift.counted")}</span><span className="v">{s.counted_cash ? formatEgp(s.counted_cash) : "—"}</span></div>
            <div className="totals__row">
              <span>{t("shift.variance")}</span>
              <span className={`v ${varianceClass(s.variance)}`}>
                <bdi dir="ltr" data-testid="variance">{shown}</bdi>{" "}
                <span className="muted">
                  {t(variancePt < 0 ? "shift.short" : variancePt > 0 ? "shift.over" : "shift.even")}
                </span>
              </span>
            </div>
            <div className="totals__row"><span>{t("shift.late")}</span><span className="v">{s.late_collections.count} · {formatEgp(s.late_collections.total)}</span></div>
            <div className="totals__row"><span>{t("shift.late_refunds")}</span><span className="v">{s.late_refunds.count} · {formatEgp(s.late_refunds.total)}</span></div>
            <div className="totals__row"><span>{t("shift.invoices")}</span><span className="v num">{s.invoices_issued}</span></div>
            <div className="totals__row"><span>{t("shift.invoices_void")}</span><span className="v num">{s.invoices_void}</span></div>
            <Link className="btn btn--secondary btn--sm" to={`/invoices?shift=${s.id}`}>
              {t("shift.review.invoices_link")}
            </Link>
          </div>

          <div className="pay__col">
            <div className="pay__label">{t("shift.review.composition")}</div>
            {/* Five money columns do not fit this column at 900: scroll them rather than clip a
                figure a manager has to reconcile. */}
            <div className="table-scroll">
            <table className="lines money-table money-table--rows drawer-methods">
              <thead>
                <tr>
                  <th>{t("shift.review.method")}</th>
                  <th className="cell-num">{t("shift.review.payments")}</th>
                  <th className="cell-num">{t("shift.review.refunds")}</th>
                  <th className="cell-num">{t("shift.review.deposits")}</th>
                  <th className="cell-num">{t("shift.review.in_drawer")}</th>
                </tr>
              </thead>
              <tbody>
                {METHODS.map((m) => (
                  <tr key={m}>
                    <td>{t(`bill.method.${m}` as MessageKey)}</td>
                    <td className="cell-num" data-label={t("shift.review.payments")}>{formatEgp(s.by_method[m].payments)}</td>
                    <td className="cell-num" data-label={t("shift.review.refunds")}>{formatEgp(s.by_method[m].refunds)}</td>
                    <td className="cell-num" data-label={t("shift.review.deposits")}>{formatEgp(s.by_method[m].deposits ?? "0.00")}</td>
                    <td className="cell-num" data-label={t("shift.review.in_drawer")}>{formatEgp(fromPiasters(toPiasters(s.by_method[m].net) + toPiasters(s.by_method[m].deposits ?? "0.00")))}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={4}>{t("shift.review.column_total")}</td>
                  <td className="cell-num" data-testid="column-total">{formatEgp(fromPiasters(columnTotalPt))}</td>
                </tr>
              </tfoot>
            </table>
            </div>
            <p className="caption muted">{t("shift.review.composition_hint")}</p>
          </div>
        </div>

        {s.note && (
          <div className="pt-pad" data-testid="cashier-note">
            <div className="pay__label">{t("shift.review.cashier_note")}</div>
            <p>{s.note}</p>
          </div>
        )}

        <div className="pt-pad">
          {s.review_state === "reviewed" ? (
            <p role="status" data-testid="reviewed-by">
              <span className="pill pill--done">{t("shift.review.state.reviewed")}</span>{" "}
              {t("shift.reviewed")} {s.reviewed_by}
              {s.reviewed_at ? ` · ${cairoStamp(s.reviewed_at)}` : ""}
              {s.review_note ? ` · ${s.review_note}` : ""}
            </p>
          ) : s.review_state === "open" ? (
            <>
              <p className="caption muted">{t("shift.review.open_shift")}</p>
              {canOverride && (
                <button className="btn btn--glass" type="button" data-testid="close-other-shift" onClick={() => setClosing(true)}>
                  {t("shift.close_other")}
                </button>
              )}
            </>
          ) : canReview ? (
            <button className="btn btn--glass" type="button" onClick={() => { setNote(""); setError(""); setOpen(true); }}>
              {t("shift.review.review_action")}
            </button>
          ) : (
            <p className="caption muted">{t("shift.review.no_permission")}</p>
          )}
        </div>
      </div>

      {open && (
        <Dialog
          title={t("shift.review.dialog_title")}
          onClose={() => setOpen(false)}
          footer={
            <>
              <button className="btn btn--ghost" type="button" onClick={() => setOpen(false)}>
                {t("shift.review.cancel")}
              </button>
              <button className="btn btn--glass" type="button" disabled={review.isPending} onClick={submit}>
                {t("shift.review.confirm")}
              </button>
            </>
          }
        >
          <p className="caption muted">{t("shift.review.dialog_hint")}</p>
          <div className="totals__row">
            <span>{t("shift.variance")}</span>
            <span className={`v ${varianceClass(s.variance)}`}><bdi dir="ltr">{shown}</bdi></span>
          </div>
          {error && <p className="field__error" role="alert">{error}</p>}
          <label className="field" htmlFor="review-note">
            <span className="field__label">
              {t("shift.review.note_label")}
              {needsNote && <span className="req"> *</span>}
            </span>
            <textarea
              id="review-note"
              className="input"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
          {needsNote && <p className="caption muted">{t("shift.review.note_required_hint")}</p>}
        </Dialog>
      )}

      {closing && (
        <Dialog
          title={t(s.cashier.id === me?.id ? "shift.close_own_title" : "shift.close_other_title")}
          onClose={() => setClosing(false)}
        >
          <p className="caption muted">
            {s.cashier.full_name}
            {s.counter ? ` · ${s.counter.name}` : ""} ·{" "}
            {t(s.cashier.id === me?.id ? "shift.close_own_hint" : "shift.close_other_hint")}
          </p>
          <CloseDrawer shift={s} onClosed={() => setClosing(false)} />
        </Dialog>
      )}
    </main>
  );
}
