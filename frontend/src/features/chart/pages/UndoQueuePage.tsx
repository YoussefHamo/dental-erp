import { useState } from "react";

import { t } from "../../../i18n";
import { shortDate } from "../../../lib/format";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { useUndoQueue, useUndoQueueActions } from "../hooks";
import type { UndoQueueRow } from "../types";
import { EmptyState } from "../../../design-system/EmptyState";
import { LoadError } from "../../../design-system/LoadError";
import { useLoadFailure } from "../../../design-system/useLoadFailure";

const errText = (err: unknown): string => {
  if (err instanceof ApiError) {
    // Worded per role by the server, so each reader sees the route they have (Youssef, 8 Dec).
    if (err.code === "entry_company_share" && err.message) return err.message;
    const known: Record<string, string> = {
      undo_not_requested: "undo.err.closed",
      undo_decision_note_required: "undo.err.note",
      no_open_shift: "undo.err.no_shift",
      invoice_discount_blocks_undo: "undo.err.discount",
    };
    const key = known[err.code];
    if (key) return t(key as Parameters<typeof t>[0]);
  }
  return t("common.generic_error");
};

const day = (iso: string | null) => (iso ? shortDate(iso.slice(0, 10)) : "");

/** The undo queue (spec 04): what waits on this caller, and their own asks. */
export function UndoQueuePage() {
  const me = useMe().data;
  const queue = useUndoQueue(Boolean(me?.permissions.includes("chart.read")));
  const { decide, cancel } = useUndoQueueActions();
  const [refusing, setRefusing] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState("");

  const fail = useLoadFailure(queue);
  const rows = queue.data?.results ?? [];
  return (
    <main className="page">
      <h1 className="page__title">{t("undos.title")}</h1>
      {fail.failed && (
        <div className="card__body">
          <LoadError error={fail.error} message={t("undos.load_error")} onRetry={() => void queue.refetch()} small />
        </div>
      )}
      <EmptyState failed={fail.failed}>
        {rows.length === 0 && !queue.isLoading && (
          <div className="card">
            <div className="card__body muted">{t("undos.empty")}</div>
          </div>
        )}
      </EmptyState>
      {rows.map((row) => (
        <Row
          key={row.id}
          row={row}
          mine={row.requested_by.id === me?.id}
          showBranch={Boolean(me && (me.role.all_branches || me.branches.length > 1))}
          refusing={refusing === row.id}
          note={note}
          busy={decide.isPending || cancel.isPending}
          onRefuseOpen={() => {
            setMsg("");
            setNote("");
            setRefusing(row.id);
          }}
          onNote={setNote}
          onApprove={() =>
            decide.mutate(
              { undo: row.id, decision: "approve", ...(note.trim() ? { note } : {}) },
              { onError: (err) => setMsg(errText(err)) },
            )
          }
          onRefuse={() => {
            if (!note.trim()) {
              setMsg(t("undo.err.note"));
              return;
            }
            decide.mutate(
              { undo: row.id, decision: "refuse", note },
              {
                onSuccess: () => setRefusing(null),
                onError: (err) => setMsg(errText(err)),
              },
            );
          }}
          onCancel={() =>
            cancel.mutate(row.id, { onError: (err) => setMsg(errText(err)) })
          }
        />
      ))}
      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
    </main>
  );
}

function Row(props: {
  row: UndoQueueRow;
  mine: boolean;
  showBranch: boolean;
  refusing: boolean;
  note: string;
  busy: boolean;
  onRefuseOpen: () => void;
  onNote: (v: string) => void;
  onApprove: () => void;
  onRefuse: () => void;
  onCancel: () => void;
}) {
  const { row } = props;
  return (
    <div className="card undos__row">
      <div className="card__body">
        <div className="undos__head">
          <b>{row.patient_name}</b>
          {props.showBranch && <span className="muted">{row.branch_name}</span>}
          <span className="muted date">{day(row.requested_at)}</span>
          {props.mine && <span className="pill">{t("undos.mine")}</span>}
        </div>
        <div className="undos__proc">
          {row.procedure} <span className="num">{row.tooth}</span>
        </div>
        <div className="undos__why">
          {t("undos.requested_by")}: {row.requested_by.name} — {row.reason}
        </div>
        <div className="undos__actions">
          {row.can_decide && (
            <>
              {/* The note box serves both answers: whatever the manager typed goes with an
                  approval as its decision_note, not only with a refusal. */}
              <button
                className="btn btn--primary btn--sm"
                type="button"
                disabled={props.busy}
                onClick={props.onApprove}
              >
                {t("undos.approve")}
              </button>
              {!props.refusing && (
                <button
                  className="btn btn--secondary btn--sm"
                  type="button"
                  disabled={props.busy}
                  onClick={props.onRefuseOpen}
                >
                  {t("undos.refuse")}
                </button>
              )}
            </>
          )}
          {props.refusing && (
            <span className="chart-entries__ask">
              <input
                className="input"
                aria-label={t("undos.note")}
                placeholder={t("undos.note")}
                value={props.note}
                onChange={(e) => props.onNote(e.target.value)}
              />
              <button
                className="btn btn--glass btn--sm"
                type="button"
                disabled={props.busy}
                onClick={props.onRefuse}
              >
                {t("undos.refuse_send")}
              </button>
            </span>
          )}
          {!row.can_decide && !props.mine && (
            <span className="muted">
              {t("undos.cannot")}
              {row.waiting_on ? ` · ${t("undos.waiting_on")} ${row.waiting_on.name}` : ""}
            </span>
          )}
          {props.mine && (
            <button
              className="btn btn--secondary btn--sm"
              type="button"
              disabled={props.busy}
              onClick={props.onCancel}
            >
              {t("undos.cancel")}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
