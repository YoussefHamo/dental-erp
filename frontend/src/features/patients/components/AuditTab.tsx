import { useState } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { formatEgp, fromPiasters } from "../../billing/money";
import type { AuditRow } from "../clinicalTypes";
import { usePatientAudit } from "../hooks";

/** The entity, in Arabic, for the object types a patient's file can produce. */
const ENTITY: Record<string, string> = {
  patient: "patients.audit.entity.patient",
  patient_document: "patients.audit.entity.document",
  prescription: "patients.audit.entity.prescription",
  consent: "patients.audit.entity.consent",
  "chart.ToothEntry": "patients.audit.entity.entry",
  "chart.TreatmentPlan": "patients.audit.entity.plan",
  invoice: "patients.audit.entity.invoice",
  payment: "patients.audit.entity.payment",
  appointment: "patients.audit.entity.appointment",
  "insurance.ApprovalRequest": "patients.audit.entity.approval",
};

/** Every action code the audit store writes, in Arabic. */
const ACTION: Record<string, string> = {
  create: "patients.audit.action.create",
  update: "patients.audit.action.update",
  soft_delete: "patients.audit.action.delete",
  "chart.entry.create": "patients.audit.action.entry_create",
  "chart.entry.price": "patients.audit.action.entry_price",
  "chart.entry.status": "patients.audit.action.entry_status",
  "chart.plan.create": "patients.audit.action.plan_create",
  "chart.plan.accept": "patients.audit.action.plan_accept",
  "chart.plan.supersede": "patients.audit.action.plan_supersede",
  "chart.tooth.set": "patients.audit.action.tooth_set",
  "chart.tooth.clear": "patients.audit.action.tooth_clear",
  permission_denied: "patients.audit.action.denied",
  "roles.create": "patients.audit.action.role_create",
  "roles.update": "patients.audit.action.role_update",
  "roles.delete": "patients.audit.action.role_delete",
  "staff.update": "patients.audit.action.staff_update",
  "staff.permissions_update": "patients.audit.action.staff_permissions",
};

/** Every field a patient's audit rows can carry, in Arabic. */
const FIELD: Record<string, string> = {
  name: "patients.audit.field.name",
  full_name: "patients.audit.field.name",
  file_number: "patients.audit.field.file_number",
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
  family_of_id: "patients.audit.field.family_of",
  payer_type: "patients.audit.field.payer_type",
  company: "patients.audit.field.company",
  company_id: "patients.audit.field.company",
  company_name: "patients.audit.field.company_name",
  medical_card_number: "patients.audit.field.medical_card_number",
  coverage_percent: "patients.audit.field.coverage_percent",
  coverage_percent_bp: "patients.audit.field.coverage_percent",
  company_share_percent_bp: "patients.audit.field.company_share_percent",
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
  size: "patients.audit.field.size",
  size_bytes: "patients.audit.field.size_bytes",
  mime: "patients.audit.field.mime",
  mime_type: "patients.audit.field.mime",
  taken_on: "patients.audit.field.taken_on",
  uploaded_by: "patients.audit.field.uploaded_by",
  uploaded_at: "patients.audit.field.uploaded_at",
  note: "patients.audit.field.note",
  reason: "patients.audit.field.reason",
  deleted_reason: "patients.audit.field.reason",
  procedure: "patients.audit.field.procedure",
  procedure_type: "patients.audit.field.procedure_type",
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
  tooth: "patients.audit.field.tooth",
  surface: "patients.audit.field.surface",
  dentition: "patients.audit.field.dentition",
  status: "patients.audit.field.status",
  price_source: "patients.audit.field.price_source",
  lines: "patients.audit.field.lines",
  number: "patients.audit.field.number",
  shift: "patients.audit.field.shift",
  starts_at: "patients.audit.field.starts_at",
  ends_at: "patients.audit.field.ends_at",
  method: "patients.audit.field.method",
  invoice: "patients.audit.field.invoice",
  total: "patients.audit.field.total",
  amount: "patients.audit.field.amount",
  paid: "patients.audit.field.paid",
  approved_amount: "patients.audit.field.approved_amount",
  requested_amount: "patients.audit.field.requested_amount",
  gross_pt: "patients.audit.field.gross",
  total_pt: "patients.audit.field.total",
  paid_pt: "patients.audit.field.paid",
  remaining_pt: "patients.audit.field.remaining",
  discount_pt: "patients.audit.field.discount",
  advance_pt: "patients.audit.field.advance",
  patient_share_pt: "patients.audit.field.patient_share",
  company_share_pt: "patients.audit.field.company_share",
  invoice_discount_pt: "patients.audit.field.invoice_discount",
  discount_reason: "patients.audit.field.discount_reason",
};

const label = (map: Record<string, string>, key: string, fallback: string) => {
  const found = map[key];
  return found ? t(found as Parameters<typeof t>[0]) : fallback;
};

type Change = { key: string; label: string; before: string | null; after: string | null };

const isNumber = (value: unknown): boolean =>
  typeof value === "number" || (typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value));

/** A list reads as a summary, never as raw JSON: the names it carries, or how many there are. */
function listSummary(items: unknown[]): string {
  const names = items.map((item) => {
    if (item === null || item === undefined) return "";
    if (typeof item === "object") {
      const row = item as Record<string, unknown>;
      const named = row.name ?? row.description ?? row.label ?? row.title ?? row.procedure;
      if (typeof named === "string" && named.trim()) return named.trim();
      return "";
    }
    return String(item);
  });
  const kept = names.filter(Boolean);
  if (kept.length === 0) return `${items.length} ${t("patients.audit.items")}`;
  const head = kept.slice(0, 3).join("، ");
  return kept.length > 3 ? `${head}…` : head;
}

/** Piasters read as money, basis points as a percentage, and nothing prints as raw JSON. */
function asText(key: string, value: unknown): string | null {
  if (value === undefined || value === null) return null;
  if (typeof value === "boolean") return value ? t("patients.audit.yes") : t("patients.audit.no");
  if (key.endsWith("_pt") && isNumber(value)) {
    return `${formatEgp(fromPiasters(Number(value)))} ${t("patients.audit.egp")}`;
  }
  if (key.endsWith("_bp") && isNumber(value)) {
    return `${formatEgp((Number(value) / 100).toFixed(2))}%`;
  }
  if (Array.isArray(value)) return listSummary(value);
  if (typeof value === "object") {
    const row = value as Record<string, unknown>;
    const named = row.name ?? row.description ?? row.label;
    if (typeof named === "string" && named.trim()) return named.trim();
    return `${Object.keys(row).length} ${t("patients.audit.items")}`;
  }
  return String(value);
}

function changesOf(row: AuditRow): Change[] {
  const after = row.after ?? {};
  const before = row.before ?? {};
  const keys = Array.from(new Set([...Object.keys(after), ...Object.keys(before)])).filter(
    (k) => k !== "id" && JSON.stringify(after[k]) !== JSON.stringify(before[k]),
  );
  return keys.map((k) => ({
    key: k,
    label: label(FIELD, k, t("patients.audit.field.other")),
    before: asText(k, before[k]),
    after: asText(k, after[k]),
  }));
}

/** One change per line, every value isolated so Arabic beside digits or a phone cannot reorder. */
function ChangeList({ row }: { row: AuditRow }) {
  const changes = changesOf(row);
  const [expanded, setExpanded] = useState(false);
  if (changes.length === 0) return <>—</>;
  const shown = expanded ? changes : changes.slice(0, 4);
  const hidden = changes.length - shown.length;
  return (
    <>
      <ul className="audit-changes">
        {shown.map((c) => (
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
      {hidden > 0 && (
        <button className="btn btn--ghost btn--sm" type="button" onClick={() => setExpanded(true)}>
          {t("patients.audit.more")} {hidden} {t("patients.audit.more_suffix")}
        </button>
      )}
    </>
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
                <td>{label(ACTION, row.action, t("patients.audit.action.other"))}</td>
                <td>{label(ENTITY, row.object_type, t("patients.audit.entity.other"))}</td>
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
