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

/** Every field a patient's audit rows can carry, in Arabic. */
const FIELD: Record<string, string> = {
  name: "patients.audit.field.name",
  file_number: "patients.audit.field.file_number",
  full_name: "patients.audit.field.name",
  phone: "patients.audit.field.phone",
  phone_raw: "patients.audit.field.phone_raw",
  phone2: "patients.audit.field.phone2",
  phone2_raw: "patients.audit.field.phone2_raw",
  national_id: "patients.audit.field.national_id",
  birth_date: "patients.audit.field.birth_date",
  gender: "patients.audit.field.gender",
  address: "patients.audit.field.address",
  source: "patients.audit.field.source",
  family_of: "patients.audit.field.family_of",
  payer_type: "patients.audit.field.payer_type",
  company: "patients.audit.field.company",
  company_name: "patients.audit.field.company_name",
  medical_card_number: "patients.audit.field.medical_card_number",
  coverage_percent: "patients.audit.field.coverage_percent",
  allergies: "patients.audit.field.allergies",
  chronic_conditions: "patients.audit.field.chronic_conditions",
  current_medication: "patients.audit.field.current_medication",
  is_pregnant: "patients.audit.field.is_pregnant",
  is_smoker: "patients.audit.field.is_smoker",
  medical_notes: "patients.audit.field.medical_notes",
  notes: "patients.audit.field.notes",
  has_medical_alerts: "patients.audit.field.has_medical_alerts",
  can_read_medical: "patients.audit.field.can_read_medical",
  branch: "patients.audit.field.branch",
  is_active: "patients.audit.field.is_active",
  size_bytes: "patients.audit.field.size_bytes",
  mime_type: "patients.audit.field.mime_type",
  taken_on: "patients.audit.field.taken_on",
  uploaded_by: "patients.audit.field.uploaded_by",
  uploaded_at: "patients.audit.field.uploaded_at",
  note: "patients.audit.field.note",
  reason: "patients.audit.field.reason",
  deleted_reason: "patients.audit.field.reason",
  procedure: "patients.audit.field.procedure",
  text_agreed: "patients.audit.field.text_agreed",
  signed_on: "patients.audit.field.signed_on",
  taken_by: "patients.audit.field.taken_by",
  version: "patients.audit.field.version",
  supersedes: "patients.audit.field.supersedes",
  signature: "patients.audit.field.signature",
  issued_on: "patients.audit.field.issued_on",
  doctor: "patients.audit.field.doctor",
  drugs: "patients.audit.field.drugs",
  patient: "patients.audit.field.patient",
  total: "patients.audit.field.total",
  amount: "patients.audit.field.amount",
  status: "patients.audit.field.status",
  starts_at: "patients.audit.field.starts_at",
  ends_at: "patients.audit.field.ends_at",
  paid: "patients.audit.field.paid",
  method: "patients.audit.field.method",
  invoice: "patients.audit.field.invoice",
  approved_amount: "patients.audit.field.approved_amount",
  requested_amount: "patients.audit.field.requested_amount",
};

type Change = { key: string; label: string; before: string | null; after: string | null };

const asText = (value: unknown): string | null => {
  if (value === undefined || value === null) return null;
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
};

function changesOf(row: AuditRow): Change[] {
  const after = row.after ?? {};
  const before = row.before ?? {};
  const keys = Array.from(new Set([...Object.keys(after), ...Object.keys(before)])).filter(
    (k) => k !== "id" && JSON.stringify(after[k]) !== JSON.stringify(before[k]),
  );
  return keys.slice(0, 4).map((k) => {
    const mapped = FIELD[k];
    return {
      key: k,
      label: mapped ? t(mapped as Parameters<typeof t>[0]) : t("patients.audit.field.other"),
      before: asText(before[k]),
      after: asText(after[k]),
    };
  });
}

/** One change per line, every value isolated so Arabic beside digits or a phone cannot reorder. */
function ChangeList({ row }: { row: AuditRow }) {
  const changes = changesOf(row);
  if (changes.length === 0) return <>—</>;
  return (
    <ul className="audit-changes">
      {changes.map((c) => (
        <li key={c.key}>
          <span className="audit-changes__label">{c.label}</span>
          {": "}
          {c.before !== null && c.after !== null ? (
            <>
              {t("patients.audit.from")} <bdi dir="auto">{c.before}</bdi>{" "}
              {t("patients.audit.to")} <bdi dir="auto">{c.after}</bdi>
            </>
          ) : (
            <bdi dir="auto">{c.after ?? c.before}</bdi>
          )}
        </li>
      ))}
    </ul>
  );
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
                <td className="caption muted">
                  <ChangeList row={row} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
