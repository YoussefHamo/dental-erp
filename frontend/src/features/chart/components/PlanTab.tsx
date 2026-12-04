import { useState } from "react";

import { t } from "../../../i18n";
import { billError } from "../../billing/errors";
import { useMe } from "../../auth/hooks";
import type { Patient } from "../../patients/types";
import { useAcceptPlan, useCreatePlan, usePlans } from "../hooks";

const STATUS_KEY = {
  proposed: "plan.status.proposed",
  accepted: "plan.status.accepted",
  superseded: "plan.status.superseded",
} as const;

/** Tab 3 of the file: alternative plans side by side, one accepted by the patient. */
export function PlanTab({ patient }: { patient: Patient }) {
  const me = useMe().data;
  const canRead = me?.permissions.includes("plans.read") ?? false;
  const canWrite = me?.permissions.includes("plans.write") ?? false;
  const canAccept = me?.permissions.includes("plans.accept") ?? false;
  const q = usePlans(patient.id, canRead);
  const create = useCreatePlan(patient.id);
  const accept = useAcceptPlan(patient.id);
  const [title, setTitle] = useState("");
  const [confirming, setConfirming] = useState<number | null>(null);

  if (!canRead) return <p className="pt-pad" role="status">{t("pt.plan.denied")}</p>;
  if (q.isPending) return <p className="pt-pad" role="status">{t("common.loading")}</p>;
  if (q.isError) return <p className="pt-pad" role="alert">{t("common.generic_error")}</p>;

  const plans = q.data.results;
  const open = plans.filter((p) => p.status !== "superseded");
  const hasAccepted = plans.some((p) => p.status === "accepted");

  return (
    <div className="pt-body pt-body--scroll pt-body--single">
      <div className="card">
        <div className="card__head"><div className="card__title">{t("pt.plan.title")}</div></div>
        {create.isError && <p className="lock-note" role="alert">{t("pt.plan.error")}</p>}
        {accept.isError && <p className="lock-note" role="alert">{billError(accept.error)}</p>}

        {canWrite && (
          <div className="chart__tools">
            <label className="chart__field">
              <span className="field__label">{t("pt.plan.new")}</span>
              <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} />
            </label>
            <button
              className="btn btn--primary"
              type="button"
              disabled={!title.trim() || create.isPending}
              onClick={() => { void create.mutateAsync({ title: title.trim() }).then(() => setTitle("")); }}
            >
              {t("pt.plan.create")}
            </button>
          </div>
        )}

        {plans.length === 0 && <p className="pt-pad muted">{t("pt.plan.empty")}</p>}

        {open.length > 1 && (
          <table className="lines" data-testid="plan-compare">
            <thead><tr><th>{t("pt.plan.name")}</th><th>{t("pt.plan.count")}</th><th>{t("pt.plan.teeth")}</th><th>{t("pt.plan.types")}</th><th>{t("pt.plan.status")}</th></tr></thead>
            <tbody>
              {open.map((p) => (
                <tr key={p.id}>
                  <td>{p.title}</td>
                  <td><span className="num">{p.summary.count}</span></td>
                  <td><span className="num ltr">{p.summary.teeth.join(" · ") || "—"}</span></td>
                  <td>{p.summary.types.join(" · ") || "—"}</td>
                  <td>{t(STATUS_KEY[p.status])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {plans.map((p) => (
          <div className="plan-row" key={p.id} data-testid={`plan-${p.id}`}>
            <div className="plan-row__head">
              <b>{p.title}</b>
              <span className={`pill pill--${p.status === "accepted" ? "confirmed" : "neutral"}`}>{t(STATUS_KEY[p.status])}</span>
              {p.doctor && <span className="muted">{p.doctor.name}</span>}
            </div>
            <div className="plan-row__meta muted">
              {t("pt.plan.count")} <span className="num">{p.summary.count}</span> · {p.summary.types.join(" · ") || t("pt.plan.no_items")}
            </div>
            {p.accepted_by && <div className="plan-row__meta muted">{t("pt.plan.accepted_by")} {p.accepted_by.name}</div>}
            {canAccept && p.status === "proposed" && confirming !== p.id && (
              <button
                className="btn btn--ghost"
                type="button"
                onClick={() => (hasAccepted ? setConfirming(p.id) : void accept.mutateAsync(p.id))}
              >
                {t("pt.plan.accept")}
              </button>
            )}
            {canAccept && confirming === p.id && (
              <div className="plan-row__confirm" role="alertdialog" aria-label={t("pt.plan.confirm_replace")}>
                <span>{t("pt.plan.confirm_replace")}</span>
                <button className="btn btn--primary" type="button" onClick={() => { setConfirming(null); void accept.mutateAsync(p.id); }}>
                  {t("pt.plan.confirm_yes")}
                </button>
                <button className="btn btn--ghost" type="button" onClick={() => setConfirming(null)}>
                  {t("pt.plan.confirm_no")}
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
