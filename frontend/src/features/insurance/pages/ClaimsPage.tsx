import { useState } from "react";
import { Navigate } from "react-router-dom";

import { Panel } from "../../../design-system/Panel";
import { t } from "../../../i18n";
import { shortDate } from "../../../lib/format";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { parseAmountInput } from "../../billing/money";
import {
  useClaimBatch,
  useClaimBatches,
  useCompanies,
  useCreateClaimBatch,
  useSettleClaimBatch,
  useSubmitClaimBatch,
} from "../hooks";
import type { ClaimBatchRow, ClaimBatchStatus } from "../types";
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

      <table className="lines chart-entries">
        <thead>
          <tr>
            <th>{t("claims.patient")}</th>
            <th>{t("claims.tooth")}</th>
            <th>{t("claims.procedure")}</th>
            <th>{t("claims.amount")}</th>
            <th>{t("claims.claim_status")}</th>
          </tr>
        </thead>
        <tbody>
          {row.lines.map((line) => (
            <tr key={line.id}>
              <td>{line.patient.full_name}</td>
              <td>
                <span className="num">{line.tooth}</span>
              </td>
              <td>{line.procedure}</td>
              <td>
                <span className="num">{line.amount}</span>
              </td>
              <td>
                {line.claim_status && CLAIM_PILL[line.claim_status] ? (
                  <span className={`pill ${CLAIM_PILL[line.claim_status]}`}>
                    {t(`claims.claim.${line.claim_status}` as Parameters<typeof t>[0])}
                  </span>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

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
