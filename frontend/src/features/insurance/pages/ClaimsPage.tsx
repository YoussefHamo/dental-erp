import { useState } from "react";
import { Navigate } from "react-router-dom";

import { Panel } from "../../../design-system/Panel";
import { t } from "../../../i18n";
import { shortDate } from "../../../lib/format";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { parseAmountInput, fromPiasters, toPiasters } from "../../billing/money";
import {
  useClaimBatch,
  useClaimBatches,
  useCompanies,
  useCreateClaimBatch,
  useSettleClaimBatch,
  useSettleClaimLine,
  useSubmitClaimBatch,
} from "../hooks";
import type {
  ClaimBatchRow,
  ClaimBatchStatus,
  ClaimLine,
  ClaimLineSettleBody,
  ClaimLineStatus,
} from "../types";
import { LoadError } from "../../../design-system/LoadError";

const PILL: Record<ClaimBatchStatus, string> = {
  open: "pill--neutral",
  submitted: "pill--info",
  paid: "pill--success",
  partial: "pill--warn",
  late: "pill--danger",
};

const LABEL: Record<ClaimBatchStatus, Parameters<typeof t>[0]> = {
  open: "claims.status.open",
  submitted: "claims.status.submitted",
  paid: "claims.status.paid",
  partial: "claims.status.partial",
  late: "claims.status.late",
};

const CLAIM_PILL: Record<string, string> = {
  requested: "pill--info",
  partial: "pill--warn",
  approved: "pill--success",
  rejected: "pill--danger",
};

const LINE_PILL: Record<ClaimLineStatus, string> = {
  unsettled: "pill--neutral",
  paid: "pill--success",
  short: "pill--warn",
  rejected: "pill--danger",
};

const LINE_LABEL: Record<ClaimLineStatus, Parameters<typeof t>[0]> = {
  unsettled: "claims.line.unsettled",
  paid: "claims.line.paid",
  short: "claims.line.short",
  rejected: "claims.line.rejected",
};

/** What the company's answer left on the patient: the line's figure less what it paid. */
const patientOf = (line: ClaimLine) =>
  line.status === "unsettled"
    ? "—"
    : fromPiasters(piastersOf(line.amount) - piastersOf(line.settled));

/** The API's EGP strings as piasters; a grouped figure reads the same. */
const piastersOf = (value: string) => toPiasters(value.replace(/,/g, ""));

/** The company's answer on one row, typed on the row itself (Youssef, 8 Dec). */
function LineAnswer({ line }: { line: ClaimLine }) {
  const settle = useSettleClaimLine(line.id);
  const [mode, setMode] = useState<ClaimLineSettleBody["status"] | null>(null);
  // Empty, not the line's price: the price is what the server refuses as "not short".
  const [paid, setPaid] = useState("");
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState("");

  const send = () => {
    setMsg("");
    if (mode === "paid") {
      settle.mutate({ status: "paid" }, { onError: (err) => setMsg(errorText(err)) });
      return;
    }
    if (mode === "short") {
      const amount = parseAmountInput(paid);
      if (amount === null) return setMsg(t("claims.err.paid"));
      settle.mutate(
        { status: "short", paid: amount, reason },
        { onError: (err) => setMsg(errorText(err)) },
      );
      return;
    }
    settle.mutate({ status: "rejected", reason }, { onError: (err) => setMsg(errorText(err)) });
  };

  if (mode === null) {
    return (
      <div className="row-actions">
        <button className="btn btn--glass btn--sm" type="button" onClick={() => setMode("paid")}>
          {t("claims.line.answer_paid")}
        </button>
        <button className="btn btn--glass btn--sm" type="button" onClick={() => setMode("short")}>
          {t("claims.line.answer_short")}
        </button>
        <button
          className="btn btn--glass btn--sm"
          type="button"
          onClick={() => setMode("rejected")}
        >
          {t("claims.line.answer_rejected")}
        </button>
      </div>
    );
  }

  return (
    <div className="row-actions">
      {mode === "short" && (
        <input
          className="input input--num"
          aria-label={t("claims.line.paid_of_line")}
          placeholder="0.00"
          inputMode="decimal"
          value={paid}
          onChange={(e) => setPaid(e.target.value)}
        />
      )}
      {mode !== "paid" && (
        <input
          className="input"
          aria-label={t("claims.line.reason")}
          placeholder={t("claims.line.reason")}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          autoComplete="off"
        />
      )}
      <button
        className="btn btn--glass btn--sm"
        type="button"
        disabled={settle.isPending}
        onClick={send}
      >
        {t("claims.line.save")}
      </button>
      <button
        className="btn btn--glass btn--sm"
        type="button"
        onClick={() => {
          setMode(null);
          setMsg("");
        }}
      >
        {t("common.cancel")}
      </button>
      {msg && (
        <span className="field__error" role="alert">
          {msg}
        </span>
      )}
    </div>
  );
}

const day = (iso: string | null) => (iso ? shortDate(iso.slice(0, 10)) : "—");

/** The months a batch can be opened for: this month and the eleven before it, newest first. */
const recentMonths = () => {
  const out: { value: string; label: string }[] = [];
  const now = new Date();
  for (let back = 0; back < 12; back += 1) {
    const d = new Date(now.getFullYear(), now.getMonth() - back, 1);
    const value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    out.push({
      value,
      label: new Intl.DateTimeFormat("ar-EG", { month: "long", year: "numeric" }).format(d),
    });
  }
  return out;
};
const monthOf = (iso: string) => iso.slice(0, 7);

/** "2026-12" as "ديسمبر ٢٠٢٦", the month the batch carries. */
const monthLabel = (iso: string) => {
  const [year, month] = monthOf(iso).split("-");
  return new Intl.DateTimeFormat("ar-EG", { month: "long", year: "numeric" }).format(
    new Date(Number(year), Number(month) - 1, 1),
  );
};

function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    const known: Record<string, string> = {
      claim_batch_closed: "claims.err.closed",
      claim_batch_empty: "claims.err.empty",
      claim_batch_needs_line_figures: "claims.err.needs_lines",
      claim_lines_do_not_add_up: "claims.err.lines_sum",
      claim_line_answered: "claims.err.line_answered",
      claim_batch_open: "claims.err.line_open",
      claim_batch_settled: "claims.err.line_closed",
      bad_line_answer: "claims.err.line_answer",
      bad_short_amount: "claims.err.short_amount",
      line_reason_required: "claims.err.line_reason",
      bad_paid_amount: "claims.err.paid",
      paid_above_claim: "claims.err.paid_above",
      unknown_claim_batch: "claims.err.unknown",
      unknown_company: "claims.err.company",
    };
    const key = known[err.code];
    if (key) return t(key as Parameters<typeof t>[0]);
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("common.generic_error");
}

function NewBatchForm({ onDone }: { onDone: (id: number) => void }) {
  const companies = useCompanies();
  const create = useCreateClaimBatch();
  const [companyId, setCompanyId] = useState<number | null>(null);
  const [month, setMonth] = useState("");
  const [msg, setMsg] = useState("");

  const submit = () => {
    setMsg("");
    if (!companyId || !month) return setMsg(t("claims.err.required"));
    create.mutate(
      { company: companyId, month: `${month}-01` },
      {
        onSuccess: (row) => onDone(row.id),
        onError: (err) => setMsg(errorText(err)),
      },
    );
  };

  return (
    <form
      className="perm-form"
      onSubmit={(ev) => {
        ev.preventDefault();
        submit();
      }}
      noValidate
    >
      <div className="field">
        <label className="field__label" htmlFor="claim-company">
          {t("claims.company")}
        </label>
        <select
          className="input"
          id="claim-company"
          value={companyId ?? ""}
          onChange={(e) => setCompanyId(e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">{t("claims.pick_company")}</option>
          {(companies.data ?? []).map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label className="field__label" htmlFor="claim-month">
          {t("claims.month")}
        </label>
        <select
          className="input"
          id="claim-month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        >
          <option value="">{t("claims.pick_month")}</option>
          {recentMonths().map((m) => (
            <option key={m.value} value={m.value}>
              {m.label}
            </option>
          ))}
        </select>
      </div>
      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button className="btn btn--glass" type="submit" disabled={create.isPending}>
          {create.isPending ? t("perm.saving") : t("claims.open_batch")}
        </button>
      </div>
    </form>
  );
}

function BatchDetail({
  id,
  canManage,
  onDone,
}: {
  id: number;
  canManage: boolean;
  onDone: () => void;
}) {
  const batch = useClaimBatch(id);
  const submit = useSubmitClaimBatch(id);
  const settle = useSettleClaimBatch(id);
  const [paid, setPaid] = useState("");
  const [notes, setNotes] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [msg, setMsg] = useState("");

  if (batch.isPending) return <p className="muted">{t("common.loading")}</p>;
  if (batch.isError || !batch.data) return <p className="muted">{t("claims.load_error")}</p>;
  const row = batch.data;

  const canAnswer = canManage && row.status === "submitted";
  // The typed total is the check on this: it has to equal what the lines say, to the piaster.
  const answeredSum = fromPiasters(
    row.lines.reduce((sum, line) => sum + piastersOf(line.settled), 0),
  );

  const settleNow = () => {
    setMsg("");
    const amount = parseAmountInput(paid);
    if (amount === null) return setMsg(t("claims.err.paid"));
    settle.mutate(
      { paid: amount, notes },
      { onSuccess: onDone, onError: (err) => setMsg(errorText(err)) },
    );
  };

  return (
    <div className="perm-form">
      <dl className="perm-facts">
        <div>
          <dt>{t("claims.company")}</dt>
          <dd>{row.company.name}</dd>
        </div>
        <div>
          <dt>{t("claims.month")}</dt>
          <dd className="num">{monthLabel(row.month)}</dd>
        </div>
        <div>
          <dt>{t("claims.claimed")}</dt>
          <dd className="num">{row.claimed}</dd>
        </div>
        <div>
          <dt>{t("claims.paid")}</dt>
          <dd className="num">{row.paid}</dd>
        </div>
        <div>
          <dt>{t("claims.status_label")}</dt>
          <dd>
            <span className={`pill ${PILL[row.status]}`}>{t(LABEL[row.status])}</span>
          </dd>
        </div>
        <div>
          <dt>{t("claims.lines_count")}</dt>
          <dd className="num">{row.lines_count}</dd>
        </div>
      </dl>

      <div className="claim-lines">
        {row.lines.map((line) => (
          <article className="claim-line" key={line.id}>
            <div className="claim-line__head">
              <span className="claim-line__name">{line.patient.full_name}</span>
              <span className="num muted">· {line.tooth}</span>
              <span>{line.procedure}</span>
              {line.claim_status && CLAIM_PILL[line.claim_status] ? (
                <span className={`pill ${CLAIM_PILL[line.claim_status]}`}>
                  {t(`claims.claim.${line.claim_status}` as Parameters<typeof t>[0])}
                </span>
              ) : null}
              <span className={`pill ${LINE_PILL[line.status]}`}>{t(LINE_LABEL[line.status])}</span>
            </div>
            <dl className="perm-facts">
              <div>
                <dt>{t("claims.line.price")}</dt>
                <dd className="num">{line.amount}</dd>
              </div>
              <div>
                <dt>{t("claims.line.company_figure")}</dt>
                <dd className="num">{line.status === "unsettled" ? "—" : line.settled}</dd>
              </div>
              <div>
                <dt>{t("claims.line.patient_share")}</dt>
                <dd className="num">{patientOf(line)}</dd>
              </div>
            </dl>
            {line.reason ? <p className="caption muted">{line.reason}</p> : null}
            {canAnswer && line.status === "unsettled" ? <LineAnswer line={line} /> : null}
          </article>
        ))}
      </div>

      {canAnswer && (
        <p className="field__hint">
          {t("claims.lines_sum_hint")} <span className="num">{answeredSum}</span>
        </p>
      )}

      {canManage && row.status === "open" && (
        <div className="field">
          {!confirming ? (
            <button className="btn btn--glass" type="button" onClick={() => setConfirming(true)}>
              {t("claims.submit")}
            </button>
          ) : (
            <p className="perm-warn" role="status">
              {t("claims.submit_confirm")}{" "}
              <button
                className="btn btn--glass btn--sm"
                type="button"
                disabled={submit.isPending}
                onClick={() =>
                  submit.mutate(undefined, {
                    onSuccess: onDone,
                    onError: (err) => setMsg(errorText(err)),
                  })
                }
              >
                {t("claims.submit_yes")}
              </button>
            </p>
          )}
        </div>
      )}

      {canManage && row.status === "submitted" && (
        <div className="field">
          <label className="field__label" htmlFor={`paid-${row.id}`}>
            {t("claims.paid_amount")}
          </label>
          <input
            className="input input--num"
            id={`paid-${row.id}`}
            inputMode="decimal"
            value={paid}
            onChange={(e) => setPaid(e.target.value)}
          />
          <span className="field__hint">{t("claims.paid_hint")}</span>
          <label className="field__label" htmlFor={`notes-${row.id}`}>
            {t("claims.notes")}
          </label>
          <input
            className="input"
            id={`notes-${row.id}`}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            autoComplete="off"
          />
          <div className="pt-form__actions">
            <button className="btn btn--glass" type="button" disabled={settle.isPending} onClick={settleNow}>
              {t("claims.settle")}
            </button>
          </div>
        </div>
      )}

      {row.notes && (
        <p className="perm-note">
          <b>{t("claims.notes")}:</b> {row.notes}
        </p>
      )}

      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
    </div>
  );
}

export function ClaimsPage() {
  const me = useMe();
  const allowed = me.data?.permissions.includes("claims.read") ?? false;
  const canManage = me.data?.permissions.includes("claims.manage") ?? false;
  const [openId, setOpenId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const batches = useClaimBatches(undefined, allowed);

  if (me.isPending) return <p className="pt-pad" role="status">{t("common.loading")}</p>;
  if (me.data && !allowed) return <Navigate to="/" replace />;

  const rows: ClaimBatchRow[] = batches.data ?? [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("claims.title")}</h1>
          <p className="page-head__sub">{t("claims.sub")}</p>
        </div>
        <div className="spacer" />
        {canManage && (
          <button className="btn btn--glass btn--sm" type="button" onClick={() => setCreating(true)}>
            {t("claims.new_batch")}
          </button>
        )}
      </div>

      <div className="card">
        <div className="card__head">
          <div>
            <div className="card__title">{t("claims.batches")}</div>
            <div className="card__sub">{t("claims.batches_hint")}</div>
          </div>
        </div>
        {batches.isPending ? (
          <div className="card__body muted" role="status">
            {t("common.loading")}
          </div>
        ) : batches.isError ? (
          <div className="card__body" role="alert">
            <LoadError
              error={batches.error}
              message={t("claims.load_error")}
              onRetry={() => void batches.refetch()}
              small
            />
          </div>
        ) : rows.length === 0 ? (
          <div className="card__body muted">{t("claims.empty")}</div>
        ) : (
          <table className="lines">
            <thead>
              <tr>
                <th>{t("claims.company")}</th>
                <th>{t("claims.month")}</th>
                <th>{t("claims.status_label")}</th>
                <th>{t("claims.lines_count")}</th>
                <th>{t("claims.claimed")}</th>
                <th>{t("claims.paid")}</th>
                <th>{t("claims.sent_at")}</th>
                <th>{t("claims.settled_at")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} aria-selected={openId === row.id}>
                  <td>
                    <b>{row.company.name}</b>
                  </td>
                  <td>
                    <span className="num">{monthLabel(row.month)}</span>
                  </td>
                  <td>
                    <span className={`pill ${PILL[row.status]}`}>{t(LABEL[row.status])}</span>
                  </td>
                  <td>
                    <span className="num">{row.lines_count}</span>
                  </td>
                  <td>
                    <span className="num">{row.claimed}</span>
                  </td>
                  <td>
                    <span className="num">{row.paid}</span>
                  </td>
                  <td>
                    <span className="date">{day(row.submitted_at)}</span>
                  </td>
                  <td>
                    <span className="date">{day(row.settled_at)}</span>
                  </td>
                  <td>
                    <button
                      className="btn btn--secondary btn--sm"
                      type="button"
                      onClick={() => setOpenId(row.id)}
                    >
                      {t("perm.view")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {creating && (
        <Panel title={t("claims.new_batch")} onClose={() => setCreating(false)}>
          <NewBatchForm
            onDone={(id) => {
              setCreating(false);
              setOpenId(id);
            }}
          />
        </Panel>
      )}

      {openId !== null && (
        <Panel title={t("claims.batch")} onClose={() => setOpenId(null)}>
          <BatchDetail
            id={openId}
            canManage={canManage}
            onDone={() => {
              void batches.refetch();
              setOpenId(null);
            }}
          />
        </Panel>
      )}
    </>
  );
}
