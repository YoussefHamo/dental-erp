import { useState } from "react";
import { Link } from "react-router-dom";

import { t, type MessageKey } from "../../../i18n";
import { shortDate } from "../../../lib/format";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { useRefundActions, useRefundQueue } from "../hooks";
import { formatEgp } from "../money";
import type { RefundRequestRow } from "../types";
import { EmptyState } from "../../../design-system/EmptyState";
import { LoadError } from "../../../design-system/LoadError";

const errText = (err: unknown): string => {
  if (err instanceof ApiError) {
    const known: Record<string, string> = {
      refund_self_decision: "refund.err.self",
      refund_approver_cannot_pay: "refund.err.approver_pays",
      refund_not_requested: "refund.err.answered",
      refund_not_approved: "refund.err.not_approved",
      refund_not_paid: "refund.err.not_paid",
      refund_note_required: "refund.err.note",
      refund_too_big: "refund.err.too_big",
      refund_already_requested: "refund.err.open",
      refund_cancel_not_allowed: "refund.err.cancel",
      no_open_shift: "refund.err.shift",
      refund_not_open: "refund.err.closed",
    };
    const key = known[err.code];
    if (key) return t(key as MessageKey);
  }
  return t("common.generic_error");
};

const day = (iso: string | null) => (iso ? shortDate(iso.slice(0, 10)) : "—");

const statusKey = (r: RefundRequestRow): MessageKey => (`refund.status.${r.status}` as MessageKey);

function Row({
  row,
  noteFor,
  note,
  onNote,
  onOpenNote,
  onSendNote,
  onCloseNote,
  onApprove,
  busy,
}: {
  row: RefundRequestRow;
  noteFor: { id: number; kind: "reject" | "cancel" } | null;
  note: string;
  onNote: (v: string) => void;
  onOpenNote: (id: number, kind: "reject" | "cancel") => void;
  onSendNote: (row: RefundRequestRow) => void;
  onCloseNote: () => void;
  onApprove: (row: RefundRequestRow) => void;
  busy: boolean;
}) {
  return (
    <div className="card refund-row">
      <div className="card__head">
        <div className="card__title">
          {row.patient.full_name} <span className="ltr num muted">{row.patient.file_number}</span>
        </div>
        <div className="spacer" />
        <span className="pill pill--neutral"><span className="pill__dot" />{t(statusKey(row))}</span>
      </div>
      <div className="refund-row__facts">
        <div><span className="inv-fact__k">{t("refund.amount")}</span><b className="num">{formatEgp(row.amount)}</b></div>
        <div>
          <span className="inv-fact__k">{t("refund.invoice")}</span>
          <Link className="ltr num" to={`/invoices/${row.invoice.id}`}>{row.invoice.number ?? t("bill.no_number")}</Link>
        </div>
        <div><span className="inv-fact__k">{t("refund.payment")}</span><span>{t(`bill.method.${row.payment.method}` as MessageKey)} · {formatEgp(row.payment.amount)}</span></div>
        <div><span className="inv-fact__k">{t("refund.payment_day")}</span><span className="date">{day(row.payment.received_at)}</span></div>
        <div><span className="inv-fact__k">{t("refund.asked_by")}</span><span>{row.requested_by.full_name}</span></div>
        <div><span className="inv-fact__k">{t("refund.asked_on")}</span><span className="date">{day(row.requested_at)}</span></div>
        {row.decided_by && (
          <div>
            <span className="inv-fact__k">{t("refund.decided_by")}</span>
            <span>{row.decided_by.full_name} · <span className="date">{day(row.decided_at)}</span></span>
          </div>
        )}
      </div>
      <p className="refund-row__reason">{row.reason}</p>
      {row.decision_note && <p className="caption muted">{row.decision_note}</p>}
      {row.cancel_note && (
        <p className="caption muted">{t("refund.canceled_note")}: {row.cancel_note} · {row.canceled_by?.full_name}</p>
      )}
      <div className="refund-row__links">
        <Link className="link" to={`/patients/${row.patient.id}`}>{t("refund.open_file")}</Link>
        <Link className="link" to="/approvals">{t("refund.open_approvals")}</Link>
      </div>
      <div className="refund-row__actions">
        {row.can_decide && (
          <>
            <button className="btn btn--glass btn--sm" type="button" disabled={busy} onClick={() => onApprove(row)}>
              {t("refund.approve")}
            </button>
            <button className="btn btn--secondary btn--sm" type="button" onClick={() => onOpenNote(row.id, "reject")}>{t("refund.reject")}</button>
          </>
        )}
        {row.can_cancel && (row.status === "requested" || row.status === "approved") && (
          <button className="btn btn--secondary btn--sm" type="button" onClick={() => onOpenNote(row.id, "cancel")}>{t("refund.cancel")}</button>
        )}
        {row.status === "paid" && (
          <span className="caption muted">
            {t("refund.paid_on")} <span className="date">{day(row.paid_at)}</span> · {row.paid_by?.full_name}
          </span>
        )}
        {row.status === "paid" && row.voucher_print_count > 0 && (
          <span className="caption muted refund-row__prints" data-testid="voucher-prints">
            {row.voucher_print_count === 1 ? (
              <>{t("refund.voucher_printed")} · <span className="date">{day(row.voucher_last_printed_at)}</span></>
            ) : (
              <>
                {t("refund.voucher_reprinted")} <span className="num">{row.voucher_print_count}</span> {t("refund.voucher_times")}
                {" · "}{t("refund.voucher_last")} {row.voucher_last_printed_by?.full_name ?? "—"}
                {" · "}<span className="date">{day(row.voucher_last_printed_at)}</span>
                {/* The original stays visible, on its own line, never mixed with the last copy. */}
                <span className="refund-row__prints-first">
                  {t("refund.voucher_first")} {row.voucher_first_printed_by?.full_name ?? "—"}
                  {" · "}<span className="date">{day(row.voucher_first_printed_at)}</span>
                </span>
              </>
            )}
          </span>
        )}
      </div>
      {noteFor?.id === row.id && (
        <div className="refund-row__note">
          <input
            className="input"
            aria-label={noteFor.kind === "reject" ? t("refund.reject_reason") : t("refund.cancel_reason")}
            placeholder={noteFor.kind === "reject" ? t("refund.reject_reason") : t("refund.cancel_reason")}
            value={note}
            onChange={(e) => onNote(e.target.value)}
          />
          <button className="btn btn--glass btn--sm" type="button" onClick={() => onSendNote(row)}>{t("common.save")}</button>
          <button className="btn btn--secondary btn--sm" type="button" onClick={onCloseNote}>{t("bill.cancel")}</button>
        </div>
      )}
    </div>
  );
}

/** طلبات الاسترداد: the reviewer's whole surface (MONEY-RULES 39). */
export function RefundQueuePage() {
  const me = useMe().data;
  const allowed = Boolean(
    me?.permissions.includes("payments.refund_approve") ||
      me?.permissions.includes("payments.refund_execute"),
  );
  const queue = useRefundQueue(allowed);
  // The paid ones are their own question: what went out, and who reprinted the voucher.
  const paidQueue = useRefundQueue(allowed, { status: "paid" });
  const { decide, cancel } = useRefundActions();
  const [noteFor, setNoteFor] = useState<{ id: number; kind: "reject" | "cancel" } | null>(null);
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState("");

  const rows = queue.data?.results ?? [];
  const waiting = rows.filter((r) => r.status === "requested");
  const promised = rows.filter((r) => r.status === "approved");
  const paidOut = paidQueue.data?.results ?? [];
  const answered = rows.filter((r) => r.status === "rejected" || r.status === "canceled");

  const openNote = (id: number, kind: "reject" | "cancel") => {
    setMsg("");
    setNote("");
    setNoteFor({ id, kind });
  };

  const sendNote = (row: RefundRequestRow) => {
    if (!noteFor) return;
    if (!note.trim()) {
      setMsg(t("refund.err.note"));
      return;
    }
    if (noteFor.kind === "reject") {
      decide.mutate(
        { id: row.id, decision: "reject", note },
        { onSuccess: () => setNoteFor(null), onError: (e) => setMsg(errText(e)) },
      );
    } else {
      cancel.mutate(
        { id: row.id, note },
        { onSuccess: () => setNoteFor(null), onError: (e) => setMsg(errText(e)) },
      );
    }
  };

  if (!allowed) return <main className="page"><p role="status">{t("refund.denied")}</p></main>;

  const shared = {
    noteFor,
    note,
    onNote: setNote,
    onOpenNote: openNote,
    onSendNote: sendNote,
    onCloseNote: () => setNoteFor(null),
    onApprove: (row: RefundRequestRow) =>
      decide.mutate({ id: row.id, decision: "approve" }, { onError: (e) => setMsg(errText(e)) }),
    busy: decide.isPending || cancel.isPending,
  };

  return (
    <main className="page">
      <h1 className="page__title">{t("refund.title")}</h1>
      {msg && <p className="field__error" role="alert">{msg}</p>}
      {queue.isPending && <p className="muted" role="status">{t("common.loading")}</p>}
      {queue.isError && (
        <div className="card__body">
          <LoadError error={queue.error} message={t("refund.load_error")} onRetry={() => void queue.refetch()} small />
        </div>
      )}
      <EmptyState failed={queue.isError}>
        {!queue.isPending && rows.length === 0 && (
            <div className="card"><div className="card__body muted">{t("refund.empty")}</div></div>
        )}
      </EmptyState>
      {waiting.length > 0 && (
        <>
          <h2 className="section-title">{t("refund.waiting")} <span className="muted">{waiting.length}</span></h2>
          {waiting.map((r) => <Row key={r.id} row={r} {...shared} />)}
        </>
      )}
      {promised.length > 0 && (
        <>
          <h2 className="section-title">{t("refund.promised")} <span className="muted">{promised.length}</span></h2>
          {promised.map((r) => <Row key={r.id} row={r} {...shared} />)}
        </>
      )}
      {paidOut.length > 0 && (
        <>
          <h2 className="section-title">{t("refund.paid")}</h2>
          {paidOut.map((r) => <Row key={r.id} row={r} {...shared} />)}
        </>
      )}
      {answered.length > 0 && (
        <>
          <h2 className="section-title">{t("refund.answered")}</h2>
          {answered.map((r) => <Row key={r.id} row={r} {...shared} />)}
        </>
      )}
    </main>
  );
}
