import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import type { AuditRow } from "../clinicalTypes";
import { usePatientAudit } from "../hooks";

/** The entity, in Arabic, for the object types a patient's file can produce. */
const ENTITY: Record<string, string> = {
  patient: "patients.audit.entity.patient",
  patient_document: "patients.audit.entity.document",
  prescription: "patients.audit.entity.prescription",
  consent: "patients.audit.entity.consent",
  "chart.ToothEntry": "patients.audit.entity.entry",
  invoice: "patients.audit.entity.invoice",
  payment: "patients.audit.entity.payment",
  appointment: "patients.audit.entity.appointment",
  "insurance.ApprovalRequest": "patients.audit.entity.approval",
};

const ACTION: Record<string, string> = {
  create: "patients.audit.action.create",
  update: "patients.audit.action.update",
  soft_delete: "patients.audit.action.delete",
};

const label = (map: Record<string, string>, key: string, fallback: string) => {
  const found = map[key];
  return found ? t(found as Parameters<typeof t>[0]) : fallback;
};

function whatChanged(row: AuditRow): string {
  const after = row.after ?? {};
  const before = row.before ?? {};
  const keys = Array.from(new Set([...Object.keys(after), ...Object.keys(before)])).filter(
    (k) => k !== "id" && JSON.stringify(after[k]) !== JSON.stringify(before[k]),
  );
  if (keys.length === 0) return "—";
  return keys
    .slice(0, 4)
    .map((k) => `${k}: ${String(before[k] ?? "—")} ← ${String(after[k] ?? "—")}`)
    .join("، ");
}

export function AuditTab({ patient }: { patient: number }) {
  const rows = usePatientAudit(patient);

  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">
          <Icon name="history" /> {t("patients.tab.audit")}
        </div>
      </div>
      <p className="caption muted pt-pad">{t("patients.audit.hint")}</p>
      {rows.isPending ? (
        <p className="pt-pad muted">{t("common.loading")}</p>
      ) : rows.isError ? (
        <p className="pt-pad" role="alert">
          {t("patients.audit.load_error")}
        </p>
      ) : rows.data.results.length === 0 ? (
        <p className="pt-pad caption muted">{t("patients.audit.empty")}</p>
      ) : (
        <table className="lines">
          <thead>
            <tr>
              <th>{t("patients.audit.when")}</th>
              <th>{t("patients.audit.who")}</th>
              <th>{t("patients.audit.what")}</th>
              <th>{t("patients.audit.entity")}</th>
              <th>{t("patients.audit.change")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.data.results.map((row) => (
              <tr key={row.id}>
                <td className="num">{row.timestamp.slice(0, 16).replace("T", " ")}</td>
                <td>
                  {row.actor_name || row.actor_employee_id || "—"}
                  {row.role_name || row.role_at_time ? (
                    <span className="muted"> · {row.role_name || row.role_at_time}</span>
                  ) : null}
                </td>
                <td>{label(ACTION, row.action, row.action)}</td>
                <td>{label(ENTITY, row.object_type, row.object_type)}</td>
                <td className="caption muted">{whatChanged(row)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
