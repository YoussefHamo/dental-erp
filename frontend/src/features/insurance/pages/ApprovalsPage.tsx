import { useState } from "react";
import { Navigate } from "react-router-dom";

import { Panel } from "../../../design-system/Panel";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { ClaimPill } from "../components/ClaimPill";
import { useApprovals, useCancelApproval, useClaimBatches, useCompanies, useDecideApproval } from "../hooks";
import { formatEgp, fromPiasters, toPiasters } from "../../billing/money";
import { shortDate } from "../../../lib/format";
import { PhoneDate } from "../../../design-system/PhoneDate";
import { Link } from "react-router-dom";
import type { ApprovalRow, ApprovalStatus } from "../types";
import { LoadError } from "../../../design-system/LoadError";

const STATUSES: (ApprovalStatus | "all")[] = [
  "requested",
  "approved",
  "partial",
  "rejected",
  "canceled",
  "all",
];

const STATUS_KEY: Record<ApprovalStatus, Parameters<typeof t>[0]> = {
  requested: "approvals.status.requested",
  partial: "approvals.status.partial",
  approved: "approvals.status.approved",
  rejected: "approvals.status.rejected",
  canceled: "approvals.status.canceled",
};

/** A coverage is a percentage, not money: "100", not "100.00" (Main, 5 Dec). */
const pctText = (value: string | null) => (value === null ? "" : String(Number(value)));

const day = (iso: string | null) => (iso ? shortDate(iso.slice(0, 10)) : "—");

/** A batch's month ("2026-12") as words, so it is never a bare 12/2026. */
const monthText = (month: string) => {
  // The API sends the batch's month as a full date, so only the year and month are read.
  const head = (month || "").slice(0, 7);
  if (!/^\d{4}-\d{2}$/.test(head)) return "—";
  return new Intl.DateTimeFormat("ar-EG-u-nu-latn-ca-gregory", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${head}-01T12:00:00Z`));
};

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
      entry_invoiced: "approvals.err.invoiced",
      claim_batch_sent: "approvals.err.batch_sent",
      frozen_money_does_not_add_up: "approvals.err.frozen_money",
    };
    const key = known[err.code];
    if (key) return t(key as Parameters<typeof t>[0]);
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("common.generic_error");
}

/** The answer form: the reviewer sets the split, and the answer is read from it (Youssef, 5 Dec). */
function DecisionForm({ row, onDone }: { row: ApprovalRow; onDone: () => void }) {
  const decide = useDecideApproval(row.id);
  // The two figures he controls for this procedure (Youssef, 7 Dec): the insurance share he types,
  // and the total when he sets one for this instance alone. Both start where the row already is,
  // so a plain full approval is one click and nothing typed twice.
  const [totalText, setTotal] = useState<string>(row.total_amount);
  const [insurance, setInsurance] = useState<string>(row.approved_amount ?? row.requested_amount);
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState("");

  // Money is added up in piasters and printed by the one formatter, the way every other figure in
  // the app is.
  const totalPt = toPiasters(totalText || "0.00");
  const insurancePt = toPiasters(insurance || "0.00");
  const valid = totalText.trim() !== "" && insurance.trim() !== "" && totalPt >= 0 && insurancePt >= 0;
  const patientAmount = valid ? formatEgp(fromPiasters(Math.max(totalPt - insurancePt, 0))) : "—";
  const outcome: ApprovalStatus | null = !valid
    ? null
    : insurancePt === 0
      ? "rejected"
      : totalPt > 0 && insurancePt >= totalPt
        ? "approved"
        : "partial";
  // A total that is not the book price is an override for this procedure, and it says so.
  const overridden = valid && totalPt !== toPiasters(row.total_amount);

  const submit = () => {
    setMsg("");
    if (!valid) return setMsg(t("approvals.err.split"));
    if (insurancePt === 0 && !reason.trim()) return setMsg(t("approvals.err.reason"));
    decide.mutate(
      {
        // Only an edited total travels: the figure the row already shows is not an override.
        ...(overridden ? { total_amount: totalText.trim() } : {}),
        insurance_amount: insurance.trim(),
        reason,
      },
      { onSuccess: onDone, onError: (err) => setMsg(errorText(err)) },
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
        <span className="field__label">{t("approvals.split")}</span>
        <p className="field__hint">{t("approvals.split_hint")}</p>
        {row.medical_card_number && (
          // Its own line: a Latin card number inside the sentence flips the whole line in Arabic.
          <p className="field__hint" data-testid="split-card">
            {t("approvals.split_card")} <span className="num">{pctText(row.coverage_percent)}</span>% ·{" "}
            <span className="num ltr">{row.medical_card_number}</span>
          </p>
        )}
        <div className="split-grid">
          <div className="split-box">
            <label className="field__label" htmlFor={`tot-${row.id}`}>
              {t("approvals.total")}
            </label>
            <div className="split-line">
              <input
                className="input input--num"
                id={`tot-${row.id}`}
                inputMode="decimal"
                dir="ltr"
                value={totalText}
                onChange={(e) => setTotal(e.target.value)}
              />
            </div>
            {overridden && <div className="split-amount">{t("approvals.overridden")}</div>}
          </div>
          <div className="split-box">
            <label className="field__label" htmlFor={`ins-${row.id}`}>
              {t("approvals.insurance")}
            </label>
            <div className="split-line">
              <input
                className="input input--num"
                id={`ins-${row.id}`}
                inputMode="decimal"
                dir="ltr"
                value={insurance}
                onChange={(e) => setInsurance(e.target.value)}
              />
            </div>
          </div>
          <div className="split-box">
            <span className="field__label">{t("approvals.patient_share")}</span>
            <div className="split-amount num">{patientAmount}</div>
          </div>
        </div>
        <p className="field__hint">{t("approvals.total_hint")}</p>
        {outcome && (
          <p className="split-outcome">
            {t("approvals.split_outcome")} <strong>{t(STATUS_KEY[outcome])}</strong>
          </p>
        )}
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`why-${row.id}`}>
          {t("approvals.reason")}
          {outcome === "rejected" && <span className="req" aria-hidden="true">*</span>}
        </label>
        <input
          className="input"
          id={`why-${row.id}`}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          autoComplete="off"
        />
      </div>
      <p className="perm-note">{t("approvals.money_note")}</p>
      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button className="btn btn--glass" type="submit" disabled={decide.isPending}>
          {decide.isPending ? t("perm.saving") : t("approvals.save_answer")}
        </button>
      </div>
    </form>
  );
}

function ApprovalDetail({
  row,
  canDecide,
  canRequest,
  onDone,
}: {
  row: ApprovalRow;
  canDecide: boolean;
  canRequest: boolean;
  onDone: () => void;
}) {
  const cancel = useCancelApproval(row.id);
  const [confirming, setConfirming] = useState(false);
  const [msg, setMsg] = useState("");
  // A reversed-after-sent row stays in the report for the paper's sake, but the server refuses a
  // decision on it with a 404. A form that cannot save reads like a bug, so it is not drawn
  // (Youssef, 7 Dec).
  const open = row.status === "requested" && !row.reversed_after_sent;

  return (
    <div className="perm-form">
      <dl className="perm-facts">
        <div>
          <dt>{t("approvals.patient")}</dt>
          <dd>{row.patient_name}</dd>
        </div>
        <div>
          <dt>{t("approvals.company")}</dt>
          <dd>{row.company.name}</dd>
        </div>
        <div>
          <dt>{t("approvals.procedure")}</dt>
          <dd>
            {row.procedure} · <span className="num">{row.tooth}</span>
          </dd>
        </div>
        <div>
          <dt>{t("approvals.amount")}</dt>
          <dd className="num">{formatEgp(row.requested_amount)}</dd>
        </div>
        <div>
          <dt>{t("approvals.sent_at")}</dt>
          <dd className="date">{day(row.sent_at)}</dd>
        </div>
        {row.approved_percent && (
          <div>
            <dt>{t("approvals.approved_percent")}</dt>
            <dd className="num">{row.approved_percent}%</dd>
          </div>
        )}
        {row.approved_amount && (
          <div>
            <dt>{t("approvals.approved_amount")}</dt>
            <dd className="num">{formatEgp(row.approved_amount)}</dd>
          </div>
        )}
        {row.approved_amount && (
          <div>
            <dt>{t("approvals.split_patient")}</dt>
            <dd className="num">
              {formatEgp(
                fromPiasters(
                  toPiasters(row.requested_amount || "0.00") - toPiasters(row.approved_amount || "0.00"),
                ),
              )}
            </dd>
          </div>
        )}
        {row.decided_at && (
          <div>
            <dt>{t("approvals.decided_at")}</dt>
            <dd className="date">{day(row.decided_at)}</dd>
          </div>
        )}
        {row.decided_by && (
          <div>
            <dt>{t("approvals.decided_by")}</dt>
            <dd>{row.decided_by.full_name}</dd>
          </div>
        )}
      </dl>

      {row.reason && (
        <p className="perm-note">
          <b>{t("approvals.reason")}:</b> {row.reason}
        </p>
      )}

      {row.reversed_after_sent && (
        <p className="perm-warn" role="status">
          {t("approvals.reversed_after_sent")}
        </p>
      )}

      {row.previous_rejection && (
        <p className="perm-warn" role="status">
          <b>{t("approvals.previous_rejection")}:</b> {row.previous_rejection.reason}{" "}
          <span className="date">{day(row.previous_rejection.decided_at)}</span>
        </p>
      )}

      {open && canRequest && (
        <div className="field">
          <button
            className="btn btn--ghost"
            type="button"
            onClick={() => setConfirming(true)}
            disabled={cancel.isPending}
          >
            {t("approvals.cancel_request")}
          </button>
          {confirming && (
            <p className="perm-warn" role="status">
              {t("approvals.cancel_confirm")}{" "}
              <button
                className="btn btn--danger btn--sm"
                type="button"
                disabled={cancel.isPending}
                onClick={() =>
                  cancel.mutate(undefined, {
                    onSuccess: onDone,
                    onError: (err) => setMsg(errorText(err)),
                  })
                }
              >
                {t("approvals.cancel_yes")}
              </button>
            </p>
          )}
        </div>
      )}

      {open && canDecide && <DecisionForm row={row} onDone={onDone} />}

      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
    </div>
  );
}

export function ApprovalsPage() {
  const me = useMe();
  const allowed = me.data?.permissions.includes("approvals.read") ?? false;
  const canDecide = me.data?.permissions.includes("approvals.decide") ?? false;
  const canRequest = me.data?.permissions.includes("approvals.request") ?? false;
  const [status, setStatus] = useState<ApprovalStatus | "all">("requested");
  const [companyId, setCompanyId] = useState<number | "all">("all");
  const [openId, setOpenId] = useState<number | null>(null);

  const approvals = useApprovals(status === "all" ? undefined : status, allowed);
  const companies = useCompanies(allowed);
  // The reviewer's second job: claims already sent to a company that have not come back paid.
  const claims = useClaimBatches(undefined, allowed);

  if (me.isPending) return <p className="pt-pad" role="status">{t("common.loading")}</p>;
  if (me.data && !allowed) return <Navigate to="/" replace />;

  const rows = (approvals.data ?? []).filter((r) => companyId === "all" || r.company.id === companyId);
  const open = rows.find((r) => r.id === openId) ?? null;
  const waiting = (claims.data ?? []).filter((b) => b.status === "submitted");

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("approvals.title")}</h1>
          <p className="page-head__sub">{t("approvals.sub")}</p>
        </div>
      </div>

      {waiting.length > 0 && (
        <div className="card" data-testid="claims-waiting">
          <div className="card__head">
            <div className="card__title">{t("approvals.claims_waiting")}</div>
            <div className="spacer" />
            <Link className="caption" to="/claims">{t("approvals.claims_link")}</Link>
          </div>
          <div className="lines-scroll">
            <table className="lines money-table approvals__batches">
              <thead>
                <tr>
                  <th>{t("approvals.claim_company")}</th>
                  <th>{t("approvals.claim_month")}</th>
                  <th>{t("approvals.claim_lines")}</th>
                  <th>{t("approvals.claim_amount")}</th>
                  <th>{t("approvals.claim_sent")}</th>
                </tr>
              </thead>
              <tbody>
                {waiting.map((b) => (
                  <tr key={b.id}>
                    <td>{b.company.name}</td>
                    <td><span className="date">{monthText(b.month)}</span></td>
                    <td><span className="num">{b.lines_count}</span></td>
                    <td className="cell-num"><span className="num">{formatEgp(b.claimed)}</span></td>
                    <td><PhoneDate iso={b.submitted_at} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="card" data-testid="approval-requests">
        <div className="card__head">
          {/* Two named jobs on one screen: claims waiting on a company, and requests waiting on
              the reviewer (Main, 5 Dec). */}
          <div className="card__title">{t("approvals.requests_title")}</div>
          <div className="spacer" />
          <div className="chart__chips" role="group" aria-label={t("approvals.filter_status")}>
            {STATUSES.map((s) => (
              <button
                key={s}
                type="button"
                className="filter-chip"
                aria-pressed={status === s}
                onClick={() => setStatus(s)}
              >
                {s === "all" ? t("approvals.all") : t(STATUS_KEY[s])}
              </button>
            ))}
          </div>
          <div className="spacer" />
          <label className="chart__field">
            <span className="field__label">{t("approvals.company")}</span>
            <select
              className="input"
              value={companyId}
              onChange={(e) => setCompanyId(e.target.value === "all" ? "all" : Number(e.target.value))}
            >
              <option value="all">{t("approvals.all_companies")}</option>
              {(companies.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
        </div>

        {approvals.isPending ? (
          <div className="card__body muted" role="status">
            {t("common.loading")}
          </div>
        ) : approvals.isError ? (
          <div className="card__body" role="alert">
            <LoadError
              error={approvals.error}
              message={t("approvals.load_error")}
              onRetry={() => void approvals.refetch()}
              small
            />
          </div>
        ) : rows.length === 0 ? (
          <div className="card__body muted">{t("approvals.empty")}</div>
        ) : (
          <div className="lines-scroll">
            <table className="lines money-table money-table--rows approvals__queue">
              <thead>
                <tr>
                  <th>{t("approvals.patient")}</th>
                  <th>{t("approvals.company")}</th>
                  <th>{t("approvals.procedure")}</th>
                  <th>{t("approvals.tooth")}</th>
                  <th>{t("approvals.amount")}</th>
                  <th>{t("approvals.status")}</th>
                  <th>{t("approvals.sent_at")}</th>
                  <th>{t("approvals.decided_at")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} aria-selected={openId === row.id}>
                    <td>
                      <b>{row.patient_name}</b>
                    </td>
                    <td>{row.company.name}</td>
                    <td>{row.procedure}</td>
                    <td className="cell-num" data-label={t("approvals.tooth")}>
                      <span className="num">{row.tooth}</span>
                    </td>
                    <td className="cell-num" data-label={t("approvals.amount")}>
                      {/* The three figures are numbers and numbers are inline-block, so without a
                          separator they ran together as "3,000,002,400.00600.00" (reviewer, 7 Dec):
                          total / what the company carries / what the patient carries. */}
                      <div className="num approvals__figures" title={t("approvals.total")}>
                        <span>{formatEgp(row.total_amount)}</span>
                        <span className="approvals__sep" aria-hidden="true">
                          /
                        </span>
                        <span className="muted" title={t("approvals.insurance")}>
                          {row.approved_amount ? formatEgp(row.approved_amount) : "—"}
                        </span>
                        <span className="approvals__sep" aria-hidden="true">
                          /
                        </span>
                        <span className="muted" title={t("approvals.patient_share")}>
                          {formatEgp(row.patient_amount)}
                        </span>
                      </div>
                      {row.total_overridden && (
                        <div className="muted">{t("approvals.overridden")}</div>
                      )}
                    </td>
                    <td>
                      <ClaimPill status={row.status} />
                    </td>
                    <td>
                      <PhoneDate iso={row.sent_at} />
                    </td>
                    <td>
                      <PhoneDate iso={row.decided_at} />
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
          </div>
        )}
      </div>

      {rows.length >= 200 && (
        <p className="perm-note" role="status">
          {t("approvals.capped")}
        </p>
      )}

      {open && (
        <Panel title={t("approvals.detail")} onClose={() => setOpenId(null)}>
          <ApprovalDetail
            row={open}
            canDecide={canDecide}
            canRequest={canRequest}
            onDone={() => setOpenId(null)}
          />
        </Panel>
      )}
    </>
  );
}
