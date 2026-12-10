import { useState } from "react";
import { Link } from "react-router-dom";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { billError } from "../errors";
import { useShiftActions } from "../hooks";
import { formatEgp, fromPiasters, parseAmountInput, toPiasters } from "../money";
import type { Shift } from "../types";

/** A patient a refused close named, in the refusal's own shape. */
export interface UnpaidPatient { id: number; name: string; invoice_id: number; invoice_number: string | null; owed: string }

/** The patients a refusal named. The list comes from the answer that refused, not from a second
 *  query that could disagree with it. */
export function unpaidFrom(e: unknown): UnpaidPatient[] {
  return e instanceof ApiError && e.code === "shift_unpaid_patients"
    ? ((e.details.patients as UnpaidPatient[] | undefined) ?? [])
    : [];
}

/**
 * Closing a drawer: the counted cash, the note, and - when the server refuses - the patients who
 * still owe and, for whoever may override, the reason box. One component so the cashier's own
 * screen and a manager closing someone else's drawer cannot drift apart (Main, 6 Dec).
 */
export function CloseDrawer({ shift, onClosed }: { shift: Shift; onClosed?: (s: Shift) => void }) {
  const { close } = useShiftActions(shift.branch.id);
  const me = useMe().data;
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  // A refused close is not a refused open: it is drawn with the button that was pressed.
  const [closeError, setCloseError] = useState("");
  const [drafts, setDrafts] = useState(false);
  const [unpaid, setUnpaid] = useState<UnpaidPatient[]>([]);
  const [overrideReason, setOverrideReason] = useState("");
  const [reasonNeeded, setReasonNeeded] = useState(false);
  // From the shift's own payload first: it is the server's answer for this shift and this person,
  // never a role code. /auth/me/ carries the same key from the same backend function, and covers
  // the case of a payload that predates it.
  const canOverride = Boolean(shift.can_override_close ?? me?.can_override_close);
  // A drawer that is not yours is refused with 403 shift_other_cashier until the request carries a
  // reason - before the server ever looks at the owing bills. Waiting for a 409 there dead-ends the
  // manager, so the reason is collected before the first attempt (reviewer, 6 Dec).
  const mine = me ? me.id === shift.cashier.id : true;
  const reasonFirst = canOverride && !mine;
  const showReason = canOverride && (reasonFirst || reasonNeeded);
  const reason = overrideReason.trim();
  const countedOk = parseAmountInput(counted);
  const variancePt = countedOk ? toPiasters(countedOk) - toPiasters(shift.expected_cash) : null;

  const send = () => {
    setCloseError("");
    setDrafts(false);
    setUnpaid([]);
    close.mutate(
      { id: shift.id, counted_cash: countedOk as string, note, ...(showReason && reason ? { override_reason: reason } : {}) },
      {
        onSuccess: (s) => onClosed?.(s),
        onError: (e) => {
          setDrafts(e instanceof ApiError && e.code === "shift_has_drafts");
          // Both refusals put the person in front of the reason box: the owing bills for their own
          // drawer, the other cashier's drawer before it will look at anything.
          setReasonNeeded(e instanceof ApiError && (e.code === "shift_other_cashier" || e.code === "shift_unpaid_patients"));
          setUnpaid(unpaidFrom(e));
          setCloseError(billError(e));
        },
      },
    );
  };

  const reasonField = (hint: string, withOverride: boolean) => (
    <div className="field">
      <label className="field__label" htmlFor="shift-override">{t("shift.override_reason")}<span className="req" aria-hidden="true">*</span></label>
      <input className="input" id="shift-override" value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} />
      <span className="caption muted">{hint}</span>
      {withOverride && (
        <button
          className="btn btn--glass"
          type="button"
          disabled={close.isPending || !countedOk || reason.length < 3}
          onClick={send}
        >{t("shift.override_close")}</button>
      )}
    </div>
  );

  return (
    <>
      <div className="field">
        <label className="field__label" htmlFor="shift-counted">{t("shift.counted")}</label>
        <div className="input-group">
          <input id="shift-counted" className="input input--num" inputMode="decimal" value={counted} onChange={(e) => setCounted(e.target.value)} />
          <span className="input-group__suffix">{t("money.egp")}</span>
        </div>
      </div>
      {variancePt !== null && (
        <p role="status" data-testid="variance">{t("shift.variance")}: <b className="num">{formatEgp(fromPiasters(variancePt))}</b> ({t(variancePt < 0 ? "shift.short" : variancePt > 0 ? "shift.over" : "shift.even")})</p>
      )}
      <div className="field">
        <label className="field__label" htmlFor="shift-note">{t("shift.note")}</label>
        <input id="shift-note" className="input" value={note} onChange={(e) => setNote(e.target.value)} />
      </div>
      <p className="lock-note">{t("shift.close_note")}</p>
      <button
        className="btn btn--glass"
        type="button"
        disabled={close.isPending || !countedOk || (showReason && reason.length < 3)}
        onClick={send}
      >
        {t("shift.close")}
      </button>
      {closeError && (
        <p className="field__error" role="alert" data-testid="close-error">
          {closeError}
          {drafts && (
            <>
              {" "}
              <Link to={`/invoices?shift=${shift.id}&status=draft`} data-testid="blocked-drafts">
                {t("shift.open_drafts")}
                {shift.drafts > 0 ? ` (${shift.drafts})` : ""}
              </Link>
            </>
          )}
        </p>
      )}
      {unpaid.length > 0 && (
        <div className="pt-pad" data-testid="shift-unpaid">
          <h2 className="card__title">{t("shift.unpaid_title")}</h2>
          <p className="caption muted">{t("shift.unpaid_note")}</p>
          <table className="lines">
            <thead><tr><th>{t("booking.patient")}</th><th>{t("bill.number")}</th><th className="cell-num">{t("bill.remaining")}</th></tr></thead>
            <tbody>
              {unpaid.map((p) => (
                <tr key={`${p.id}-${p.invoice_id}`}>
                  <td>{p.name}</td>
                  <td><Link className="ltr num" to={`/invoices/${p.invoice_id}`}>{p.invoice_number ?? t("bill.no_number")}</Link></td>
                  <td className="cell-num">{formatEgp(p.owed)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {canOverride ? reasonField(t("shift.override_hint"), true) : <p className="lock-note">{t("shift.unpaid_ask_manager")}</p>}
        </div>
      )}
      {/* A drawer that is not theirs is refused before it names any patient, so the box has to be
          there on its own, under the button, before the first attempt. */}
      {canOverride && unpaid.length === 0 && (reasonFirst || reasonNeeded) && (
        <div className="pt-pad" data-testid="shift-override-block">
          {reasonField(t("shift.other_reason_first"), false)}
        </div>
      )}
    </>
  );
}
