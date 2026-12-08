import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { shortDate } from "../../../lib/format";
import { ApiError } from "../../../lib/http";
import { Dialog } from "../../appointments/components/Dialog";
import { ClaimBandPill } from "./ClaimBandPill";
import { useRequestApproval } from "../../insurance/hooks";
import type { ApprovalRow } from "../../insurance/types";
import { useDeleteEntry, useRequestUndo, useSetEntryStatus } from "../hooks";
import type { ToothEntry, UndoRow } from "../types";

interface Props {
  patient: number;
  entries: ToothEntry[];
  approvals: ApprovalRow[];
  canRequest: boolean;
  canUndo: boolean;
  /** chart.complete: finish a recorded procedure. A permission, not the doctor role (Youssef, 8 Dec). */
  canComplete: boolean;
  /** chart.uncomplete: take a completion back, or delete the entry outright. */
  canUncomplete: boolean;
}

function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    const known: Record<string, string> = {
      reask_reason_required: "approvals.err.reask_reason",
      reject_reason_required: "approvals.err.reject_reason",
      not_a_company_patient: "approvals.err.not_company_patient",
      approval_answered: "approvals.err.answered",
      approval_percent_required: "approvals.err.percent_required",
      approval_open: "approvals.err.open",
      bad_approval_percent: "approvals.err.percent",
      entry_not_planned: "approvals.err.not_planned",
      entry_not_priced: "approvals.err.not_priced",
      entry_invoiced: "pt.chart.err.invoiced",
      doctor_required: "pt.chart.err.doctor",
      no_grade: "pt.chart.err.doctor",
      delete_reason_required: "pt.chart.err.reason",
      delete_reason_too_long: "pt.chart.err.reason",
      claim_batch_sent: "approvals.err.batch_sent",
      approval_pending: "pt.chart.err.approval_open",
      undo_reason_required: "undo.err.reason",
      undo_open: "undo.err.open",
      entry_not_completed: "undo.err.not_completed",
      no_open_shift: "undo.err.no_shift",
      undo_not_requested: "undo.err.closed",
      invoice_discount_blocks_undo: "undo.err.discount",
      undo_too_old: "undo.err.too_old",
      entry_on_sent_claim: "undo.err.sent_claim",
    };
    const key = known[err.code];
    if (key) return t(key as Parameters<typeof t>[0]);
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("common.generic_error");
}

/** Every door on this row reads the server's own sentence for a company-money refusal
 *  (MONEY-RULES 37, reviewer 8 Dec). The backend gives each door the line that is true where it is
 *  read: the undo and delete doors name the undo request, the request dialog says the undo happens
 *  by the company reviewer's approval from the procedure's own row, because a request cannot be
 *  filed from there at all. A fixed sentence here was telling one reader to file a request he cannot
 *  file and the other to file the one he had just filed (Youssef, 8 Dec). */
function exitErrorText(err: unknown): string {
  // The refusal names the route the person reading it actually has, so it comes from the server:
  // one fixed sentence here was telling the accountant to file a request he cannot file
  // (Youssef, 8 Dec).
  if (err instanceof ApiError && err.code === "entry_company_share" && err.message) {
    return err.message;
  }
  return errorText(err);
}

/** The answer that stands: a cancelled request is not one, which is how the backend reads it. */
const latestByEntry = (rows: ApprovalRow[]) => {
  const map = new Map<number, ApprovalRow>();
  for (const row of rows) {
    if (row.status === "canceled") continue;
    const seen = map.get(row.entry);
    if (!seen || seen.id < row.id) map.set(row.entry, row);
  }
  return map;
};

const day = (iso: string | null) => (iso ? shortDate(iso.slice(0, 10)) : "");

/**
 * The procedures on this chart, with the company's answer beside each one (spec 04). A rejected
 * procedure keeps its reason and date visible here, and this is where a request is asked for.
 */
export function EntriesTable({
  patient,
  entries,
  approvals,
  canRequest,
  canUndo,
  canComplete,
  canUncomplete,
}: Props) {
  const qc = useQueryClient();
  const request = useRequestApproval();
  const undoRequest = useRequestUndo(patient);
  const statusSet = useSetEntryStatus(patient);
  const removeEntry = useDeleteEntry(patient);
  const [deleting, setDeleting] = useState<ToothEntry | null>(null);
  const [deleteReason, setDeleteReason] = useState("");
  const [reverting, setReverting] = useState<ToothEntry | null>(null);
  const [revertReason, setRevertReason] = useState("");
  const [revertErr, setRevertErr] = useState("");
  const [deleteErr, setDeleteErr] = useState("");
  const [asking, setAsking] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [undoing, setUndoing] = useState<number | null>(null);
  const [undoReason, setUndoReason] = useState("");
  const [msg, setMsg] = useState("");

  const answers = latestByEntry(approvals);

  const send = (entry: number, why?: string) => {
    setMsg("");
    request.mutate(
      { entry, reason: why },
      {
        onSuccess: () => {
          setAsking(null);
          setReason("");
          void qc.invalidateQueries({ queryKey: ["chart", patient] });
        },
        onError: (err) => setMsg(errorText(err)),
      },
    );
  };

  const sendUndo = (entry: number) => {
    setMsg("");
    undoRequest.mutate(
      { entry, reason: undoReason },
      {
        onSuccess: () => {
          setUndoing(null);
          setUndoReason("");
        },
        onError: (err) => setMsg(exitErrorText(err)),
      },
    );
  };

  /** Finish or take back a recorded procedure, from the row itself (Youssef, 8 Dec). */
  const setStatus = (entry: number, status: string) => {
    setMsg("");
    statusSet.mutate({ entry, status }, { onError: (err) => setMsg(exitErrorText(err)) });
  };

  const askRevertReason = (entry: ToothEntry) => {
    setRevertErr("");
    setRevertReason("");
    setReverting(entry);
  };

  /** A wrong tooth is fixed in one press (Youssef, 8 Dec): the row is the patient's own money and
   *  nothing is billed, so a form would be the very thing the button replaces. Company money makes
   *  the same press the undo path, which will not move a third party's money without a reason, so
   *  that row asks first - and the refusal itself asks too, for a row whose share is not in the
   *  figure the screen reads. */
  const revertFrom = (entry: ToothEntry) => {
    if (entry.company_money) {
      askRevertReason(entry);
      return;
    }
    setMsg("");
    statusSet.mutate(
      { entry: entry.id, status: "planned" },
      {
        onError: (err) => {
          if (err instanceof ApiError && err.code === "undo_reason_required") {
            askRevertReason(entry);
            return;
          }
          setMsg(exitErrorText(err));
        },
      },
    );
  };

  const revertNow = () => {
    if (!reverting) return;
    setRevertErr("");
    if (!revertReason.trim()) {
      setRevertErr(t("undo.err.reason"));
      return;
    }
    statusSet.mutate(
      { entry: reverting.id, status: "planned", reason: revertReason.trim() },
      {
        onSuccess: () => {
          setReverting(null);
          setRevertReason("");
        },
        onError: (err) => setRevertErr(exitErrorText(err)),
      },
    );
  };

  const removeNow = () => {
    if (!deleting) return;
    setDeleteErr("");
    // The reason is required on both sides: the change log keeps the row, and a row that cannot
    // say why it went is the one line nobody can act on later (reviewer, 8 Dec).
    if (!deleteReason.trim()) {
      setDeleteErr(t("pt.chart.err.reason"));
      return;
    }
    removeEntry.mutate(
      { entry: deleting.id, reason: deleteReason.trim() },
      {
        onSuccess: () => {
          setDeleting(null);
          setDeleteReason("");
        },
        onError: (err) => setDeleteErr(exitErrorText(err)),
      },
    );
  };

  if (entries.length === 0) {
    return <div className="card__body muted">{t("pt.chart.entries_empty")}</div>;
  }

  return (
    <>
      <div className="chart-entries__scroll">
        <table className="lines chart-entries">
        {/* One <col> per column, in the order the cells are written. With a fixed layout the
            columns come from here and nowhere else, so a header cell and a body cell cannot size
            the same column differently (Youssef, 8 Dec). */}
        <colgroup>
          <col className="c-act" />
          <col className="c-tooth" />
          <col className="c-procedure" />
          <col className="c-surface" />
          <col className="c-amount" />
          <col className="c-company" />
          <col className="c-patient" />
          <col className="c-status" />
          <col className="c-doctor" />
          <col className="c-claim" />
          <col className="c-actions" />
        </colgroup>
        <thead>
          <tr>
            {/* The act column carries no label, like the actions column at the end, and it is
                written on every row so no row can come up a cell short of its header. */}
            <th />
            <th>{t("pt.chart.tooth")}</th>
            <th>{t("approvals.procedure")}</th>
            <th>{t("pt.chart.surface")}</th>
            <th>{t("pt.chart.amount")}</th>
            <th>{t("pt.chart.company_share")}</th>
            <th>{t("pt.chart.patient_share")}</th>
            <th>{t("pt.chart.status")}</th>
            <th>{t("pt.chart.doctor")}</th>
            <th>{t("pt.chart.claim")}</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => {
            const answer = answers.get(entry.id);
            const claim = entry.claim_status;
            const band = entry.claim_band;
            const rejected = band === "rejected";
            const askable = canRequest && (claim === "none" || rejected);
            return (
              <tr key={entry.id} className={rejected ? "is-rejected" : undefined}>
                <td className="chart-entries__act">
                  <div className="chart-entries__actrow">
                    {canComplete && (entry.status === "planned" || entry.status === "in_progress") && (
                      <button
                        className="icon-btn icon-btn--sm"
                        type="button"
                        aria-label={t("pt.chart.complete")}
                        title={claim === "requested" ? t("pt.chart.complete_waiting") : t("pt.chart.complete")}
                        disabled={claim === "requested" || statusSet.isPending}
                        onClick={() => setStatus(entry.id, "completed")}
                      >
                        <Icon name="check" />
                      </button>
                    )}
                    {canUncomplete && (entry.status === "completed" || entry.status === "completed_outside") && (
                      <button
                        className="icon-btn icon-btn--sm"
                        type="button"
                        aria-label={t("pt.chart.revert")}
                        title={t("pt.chart.revert")}
                        disabled={statusSet.isPending}
                        onClick={() => revertFrom(entry)}
                      >
                        <Icon name="history" />
                      </button>
                    )}
                    {(canUncomplete || canComplete) && (
                      <button
                        className="icon-btn icon-btn--sm"
                        type="button"
                        aria-label={t("pt.chart.delete")}
                        title={t("pt.chart.delete")}
                        disabled={removeEntry.isPending}
                        onClick={() => {
                          setDeleteErr("");
                          setDeleteReason("");
                          setDeleting(entry);
                        }}
                      >
                        <Icon name="x" />
                      </button>
                    )}
                  </div>
                </td>
                <td>
                  <span className="num">{entry.tooth}</span>
                </td>
                <td>
                  <b>{entry.procedure_type.name_ar}</b>
                  {entry.procedure_type.xray_note && (
                    // A warning, never a gate: the visit can be booked and the procedure
                    // completed whether or not the X-ray happened (Youssef, 7 Dec).
                    <div className="chart-entries__note">{t("pt.chart.xray")}</div>
                  )}
                  {rejected && answer && (
                    <div className="chart-entries__why">
                      {t("pt.chart.rejected_reason")}: {answer.reason || "—"}{" "}
                      <span className="date">{day(answer.decided_at)}</span>
                    </div>
                  )}
                </td>
                <td>{entry.surface || "—"}</td>
                {/* The figures come from the server, the same tuple the colour is read off, so a
                    number and the pill beside it can never disagree. A procedure nobody priced
                    shows a dash: zero and unpriced are different rows (Youssef, 8 Dec). */}
                {/* The figure is a `.num` span inside an ordinary cell, never `.num` on the cell
                    itself: `.num` is inline-block, and on a <td> it lifts the cell out of the
                    table's grid, which shifted every column after it (Youssef, 8 Dec). */}
                <td className="chart-entries__money">
                  <span className="num">{entry.money ? entry.money.total : "—"}</span>
                </td>
                <td className="chart-entries__money">
                  <span className="num">{entry.money?.company ?? "—"}</span>
                </td>
                <td className="chart-entries__money">
                  <span className="num">{entry.money ? entry.money.patient : "—"}</span>
                </td>
                <td>{t(`chart.status.${entry.status}` as Parameters<typeof t>[0])}</td>
                <td>{entry.doctor?.name ?? "—"}</td>
                {/* The badge keeps to this cell: its natural width is wider than the column, and
                    an unclipped cell painted it over the actions column (Youssef, 8 Dec). */}
                <td className="chart-entries__claim">
                  {band ? <ClaimBandPill band={band} /> : <span className="muted">{t("pt.chart.claim_none")}</span>}
                  {/* Waiting on the reviewer is the reason this row cannot be completed, so it
                      says so in words next to the colour (Youssef, 5 Dec). */}
                  {claim === "requested" && <div className="chart-entries__why">{t("pt.chart.awaiting_reviewer")}</div>}
                </td>
                {/* The actions cell is written on every row, whether or not it has a button, so
                    a row can never come up one cell short of its header. */}
                <td className="chart-entries__actions">
                  {entry.undo && <UndoStrip undo={entry.undo} />}
                  {canUndo && entry.status === "completed" && entry.undo?.status !== "requested" && undoing !== entry.id && (
                    <button
                      className="btn btn--secondary btn--sm"
                      type="button"
                      onClick={() => {
                        setMsg("");
                        setUndoReason("");
                        setUndoing(entry.id);
                      }}
                      disabled={undoRequest.isPending}
                    >
                      {t("pt.chart.undo")}
                    </button>
                  )}
                  {undoing === entry.id && (
                    <div className="chart-entries__ask">
                      <input
                        className="input"
                        aria-label={t("pt.chart.undo_reason")}
                        placeholder={t("pt.chart.undo_reason")}
                        value={undoReason}
                        onChange={(e) => setUndoReason(e.target.value)}
                      />
                      <button
                        className="btn btn--glass btn--sm"
                        type="button"
                        disabled={undoRequest.isPending}
                        onClick={() => {
                          if (!undoReason.trim()) {
                            setMsg(t("undo.err.reason"));
                            return;
                          }
                          sendUndo(entry.id);
                        }}
                      >
                        {t("pt.chart.undo_send")}
                      </button>
                    </div>
                  )}
                  {askable && asking !== entry.id && (
                    <button
                      className="btn btn--secondary btn--sm"
                      type="button"
                      onClick={() => {
                        setMsg("");
                        setReason("");
                        if (rejected) setAsking(entry.id);
                        else send(entry.id);
                      }}
                      disabled={request.isPending}
                    >
                      {rejected ? t("pt.chart.ask_again") : t("pt.chart.ask")}
                    </button>
                  )}
                  {asking === entry.id && (
                    <div className="chart-entries__ask">
                      <input
                        className="input"
                        aria-label={t("pt.chart.ask_again")}
                        placeholder={t("approvals.reason")}
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                      />
                      <button
                        className="btn btn--glass btn--sm"
                        type="button"
                        disabled={request.isPending}
                        onClick={() => {
                          if (!reason.trim()) {
                            setMsg(t("approvals.err.reason"));
                            return;
                          }
                          send(entry.id, reason);
                        }}
                      >
                        {t("pt.chart.ask_send")}
                      </button>
                    </div>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
        </table>
      </div>
      {msg && (
        <p className="field__error pt-pad" role="alert">
          {msg}
        </p>
      )}
      {reverting && (
        <Dialog
          title={t("pt.chart.revert_title")}
          onClose={() => {
            if (!statusSet.isPending) setReverting(null);
          }}
          footer={
            <>
              <button
                className="btn btn--secondary"
                type="button"
                onClick={() => setReverting(null)}
                disabled={statusSet.isPending}
              >
                {t("common.cancel")}
              </button>
              <button className="btn btn--primary" type="button" onClick={revertNow} disabled={statusSet.isPending}>
                {t("pt.chart.revert_confirm")}
              </button>
            </>
          }
        >
          <p>{t("pt.chart.revert_ask")}</p>
          <p>
            <b>{reverting.procedure_type.name_ar}</b> · {t("pt.chart.tooth")}{" "}
            <span className="num">{reverting.tooth}</span>
          </p>
          <div className="field">
            <label className="field__label" htmlFor="chart-revert-reason">
              {t("pt.chart.revert_reason")}
            </label>
            <input
              id="chart-revert-reason"
              className="input"
              value={revertReason}
              maxLength={300}
              placeholder={t("pt.chart.revert_reason")}
              onChange={(e) => setRevertReason(e.target.value)}
              disabled={statusSet.isPending}
            />
          </div>
          {revertErr && (
            <p className="field__error" role="alert">
              {revertErr}
            </p>
          )}
        </Dialog>
      )}
      {deleting && (
        <Dialog
          title={t("pt.chart.delete_title")}
          onClose={() => {
            if (!removeEntry.isPending) setDeleting(null);
          }}
          footer={
            <>
              <button
                className="btn btn--secondary"
                type="button"
                onClick={() => setDeleting(null)}
                disabled={removeEntry.isPending}
              >
                {t("common.cancel")}
              </button>
              <button className="btn btn--danger" type="button" onClick={removeNow} disabled={removeEntry.isPending}>
                {t("pt.chart.delete_confirm")}
              </button>
            </>
          }
        >
          {/* The confirmation names the procedure and the tooth, and says where the record goes. */}
          <p>{t("pt.chart.delete_ask")}</p>
          <p>
            <b>{deleting.procedure_type.name_ar}</b> · {t("pt.chart.tooth")}{" "}
            <span className="num">{deleting.tooth}</span>
          </p>
          <p className="muted">{t("pt.chart.delete_keeps")}</p>
          <div className="field">
            <label className="field__label" htmlFor="chart-delete-reason">
              {t("pt.chart.delete_reason")}
            </label>
            <input
              id="chart-delete-reason"
              className="input"
              value={deleteReason}
              maxLength={300}
              placeholder={t("pt.chart.delete_reason")}
              onChange={(e) => setDeleteReason(e.target.value)}
              disabled={removeEntry.isPending}
            />
          </div>
          {deleteErr && (
            <p className="field__error" role="alert">
              {deleteErr}
            </p>
          )}
        </Dialog>
      )}
    </>
  );
}

/** The undo, right on the entry: what is waiting, or what was undone and why (spec 04). */
function UndoStrip({ undo }: { undo: UndoRow }) {
  const when = (iso: string | null) => (iso ? shortDate(iso.slice(0, 10)) : "");
  if (undo.status === "requested") {
    return (
      <div className="chart-entries__why">
        {t("pt.chart.undo_from")} {undo.requested_by.name} ·{" "}
        {undo.can_decide
          ? t("pt.chart.undo_waiting_you")
          : undo.waiting_on
            ? `${t("pt.chart.undo_waiting_for")} ${undo.waiting_on.name}`
            : t("pt.chart.undo_waiting_any")}
        : {undo.reason}
      </div>
    );
  }
  if (undo.status === "approved") {
    return (
      <div className="chart-entries__why">
        {t("pt.chart.undo_done")} {t("pt.chart.undo_by")} {undo.requested_by.name}
        {undo.decided_by && (
          <>
            {" "}
            {t("pt.chart.undo_decided_by")} {undo.decided_by.name}
          </>
        )}{" "}
        <span className="date">{when(undo.applied_at)}</span>: {undo.reason}
      </div>
    );
  }
  if (undo.status === "refused") {
    return (
      <div className="chart-entries__why">
        {t("pt.chart.undo_refused")}
        {undo.decision_note ? `: ${undo.decision_note}` : ""}
      </div>
    );
  }
  return null;
}
