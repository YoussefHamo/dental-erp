import { shortDate } from "../../../lib/format";
import { useState } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { clockFromIso, clockText, parseClock } from "../../../lib/clock";
import { cairoDay } from "../../appointments/time";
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
  patient_id: "patients.audit.field.patient",
  doctor_id: "patients.audit.field.doctor",
  amount_pt: "patients.audit.field.amount",
  invoice_total_pt: "patients.audit.field.invoice_total",
  invoice_paid_pt: "patients.audit.field.invoice_paid",
  invoice_remaining_pt: "patients.audit.field.invoice_remaining",
  opening_float_pt: "patients.audit.field.opening_float",
  share_percent_bp: "patients.audit.field.share_percent",
  start: "patients.audit.field.starts_at",
  end: "patients.audit.field.ends_at",
  contract_start: "patients.audit.field.contract_start",
  contract_end: "patients.audit.field.contract_end",
  contact: "patients.audit.field.contact",
  reference: "patients.audit.field.reference",
  kind: "patients.audit.field.kind",
  late_collection: "patients.audit.field.late_collection",
};

const label = (map: Record<string, string>, key: string, fallback: string) => {
  const found = map[key];
  return found ? t(found as Parameters<typeof t>[0]) : fallback;
};

/** Fields whose value is a code from a closed list: a code the map does not know must still read Arabic. */
const ENUM_FIELDS = new Set([
  "status",
  "gender",
  "payer_type",
  "dentition",
  "surface",
  "procedure_type",
  "procedure",
  "method",
  "price_source",
  "kind",
  "mime",
  "mime_type",
  "source",
]);

/** Enum codes, in Arabic. A code that means different things in different fields is overridden below. */
const VALUE: Record<string, string> = {
  male: "patients.audit.val.male",
  female: "patients.audit.val.female",
  cash: "patients.audit.val.cash",
  corporate: "patients.audit.val.corporate",
  company: "patients.audit.val.company",
  payment: "patients.audit.val.payment",
  refund: "patients.audit.val.refund",
  price_list: "patients.audit.val.price_list",
  image: "patients.audit.val.image",
  document: "patients.audit.val.document",
  expense: "patients.audit.val.expense",
  adjustment: "patients.audit.val.adjustment",
  booked: "patients.audit.val.booked",
  confirmed: "patients.audit.val.confirmed",
  arrived: "patients.audit.val.arrived",
  progress: "patients.audit.val.progress",
  done: "patients.audit.val.done",
  noshow: "patients.audit.val.noshow",
  cancelled: "patients.audit.val.cancelled",
  canceled: "patients.audit.val.canceled",
  postponed: "patients.audit.val.postponed",
  waiting: "patients.audit.val.waiting",
  removed: "patients.audit.val.removed",
  draft: "patients.audit.val.draft",
  issued: "patients.audit.val.issued",
  void: "patients.audit.val.void",
  paid: "patients.audit.val.paid",
  partial: "patients.audit.val.partial",
  open: "patients.audit.val.open",
  submitted: "patients.audit.val.submitted",
  late: "patients.audit.val.late",
  requested: "patients.audit.val.requested",
  approved: "patients.audit.val.approved",
  rejected: "patients.audit.val.rejected",
  planned: "patients.audit.val.planned",
  in_progress: "patients.audit.val.in_progress",
  completed: "patients.audit.val.completed",
  completed_outside: "patients.audit.val.completed_outside",
  proposed: "patients.audit.val.proposed",
  accepted: "patients.audit.val.accepted",
  superseded: "patients.audit.val.superseded",
  permanent: "patients.audit.val.permanent",
  primary: "patients.audit.val.primary",
  whole: "patients.audit.val.whole",
  occlusal: "patients.audit.val.occlusal",
  mesial: "patients.audit.val.mesial",
  distal: "patients.audit.val.distal",
  buccal: "patients.audit.val.buccal",
  lingual: "patients.audit.val.lingual",
  percent: "patients.audit.val.percent",
  missing: "patients.audit.val.missing",
  crown: "patients.audit.val.crown",
  implant: "patients.audit.val.implant",
  card: "patients.audit.val.card",
  vodafone_cash: "patients.audit.val.vodafone_cash",
  instapay: "patients.audit.val.instapay",
  orange_cash: "patients.audit.val.orange_cash",
  composite1: "patients.audit.val.composite1",
  composite2: "patients.audit.val.composite2",
  composite3: "patients.audit.val.composite3",
  composite5: "patients.audit.val.composite5",
  cosmetic_filling: "patients.audit.val.cosmetic_filling",
  root_canal: "patients.audit.val.root_canal",
  cleaning: "patients.audit.val.cleaning",
  extraction: "patients.audit.val.extraction",
  other: "patients.audit.val.other",
  CONS: "patients.audit.val.cons",
  COMP: "patients.audit.val.comp",
  RCT: "patients.audit.val.rct",
  "CROWN-ZR": "patients.audit.val.crown_zr",
  SCALE: "patients.audit.val.scale",
  EXT: "patients.audit.val.ext",
  GET: "patients.audit.val.get",
  POST: "patients.audit.val.post",
  PUT: "patients.audit.val.put",
  PATCH: "patients.audit.val.patch",
  DELETE: "patients.audit.val.delete",
  DEMO: "patients.audit.val.demo",
  walk_in: "patients.audit.val.walk_in",
  referral: "patients.audit.val.referral",
  phone: "patients.audit.val.phone",
  online: "patients.audit.val.online",
  "image/jpeg": "patients.audit.val.jpeg",
  "image/png": "patients.audit.val.png",
  "application/pdf": "patients.audit.val.pdf",
};

/** One code, different meanings: the field decides. */
const VALUE_BY_FIELD: Record<string, Record<string, string>> = {
  payer_type: { cash: "patients.audit.val.payer_cash", corporate: "patients.audit.val.payer_corporate" },
  price_source: { cash: "patients.audit.val.price_cash", company: "patients.audit.val.price_company" },
  method: {
    cash: "patients.audit.val.cash",
    card: "patients.audit.val.card",
    vodafone_cash: "patients.audit.val.vodafone_cash",
    instapay: "patients.audit.val.instapay",
    orange_cash: "patients.audit.val.orange_cash",
  },
  kind: {
    payment: "patients.audit.val.payment",
    refund: "patients.audit.val.refund",
    price_list: "patients.audit.val.price_list",
    image: "patients.audit.val.image",
    document: "patients.audit.val.document",
  },
};

/** Keys that point at another row: the reader gets the name we know, or the number marked as a number. */
const REFERENCE = new Set(["patient", "shift", "invoice", "supersedes", "family_of", "company", "doctor"]);

type Ctx = { patientId: number; patientName?: string };

const enumText = (key: string, code: string): string | null => {
  const found = VALUE_BY_FIELD[key]?.[code] ?? VALUE[code];
  return found ? t(found as Parameters<typeof t>[0]) : null;
};

const looksLikeCode = (value: string): boolean =>
  /^[A-Za-z][A-Za-z0-9_./-]*$/.test(value) && value.length <= 40;

type Change = { key: string; label: string; before: string | null; after: string | null };

const isNumber = (value: unknown): boolean =>
  typeof value === "number" || (typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value));

/** Nothing was recorded: a create row carries every column, and most of them are blank. */
const isEmpty = (value: unknown): boolean => {
  if (value === null || value === undefined || value === "") return true;
  if (Array.isArray(value)) return value.length === 0;
  if (typeof value === "object") return Object.keys(value as Record<string, unknown>).length === 0;
  return false;
};

/** A list reads as a summary, never as raw JSON: the names it carries, or how many there are. */
function listSummary(items: unknown[]): string {
  const parts = items.map((item) => {
    if (item === null || item === undefined) return "";
    if (typeof item !== "object") {
      const text = String(item);
      return enumText("procedure", text) ?? text;
    }
    const row = item as Record<string, unknown>;
    const named = row.name ?? row.description ?? row.label ?? row.title;
    if (typeof named === "string" && named.trim()) return named.trim();
    const code = row.procedure ?? row.code;
    if (typeof code === "string") {
      // a code we know reads as the procedure's name; one we do not stays as the store wrote it
      const mapped = enumText("procedure", code) ?? code;
      const qty = Number(row.quantity ?? 1);
      return qty > 1 ? `${mapped} ×${qty}` : mapped;
    }
    return "";
  });
  const kept = parts.filter(Boolean);
  if (kept.length === 0) return `${items.length} ${t("patients.audit.items")}`;
  const head = kept.slice(0, 3).join("، ");
  return kept.length > 3 ? `${head}…` : head;
}

/** Piasters read as money, basis points as a percentage, codes as Arabic, and nothing prints as raw JSON. */
function asText(key: string, value: unknown, ctx: Ctx): string | null {
  if (value === undefined || value === null) return null;
  if (typeof value === "boolean") return value ? t("patients.audit.yes") : t("patients.audit.no");
  if (Array.isArray(value)) return listSummary(value);
  if (typeof value === "object") {
    const row = value as Record<string, unknown>;
    const named = row.name ?? row.description ?? row.label;
    if (typeof named === "string" && named.trim()) return named.trim();
    return `${Object.keys(row).length} ${t("patients.audit.items")}`;
  }
  if (REFERENCE.has(key) || key.endsWith("_id")) {
    const id = String(value);
    const isThisPatient = key === "patient" || key === "patient_id";
    if (isThisPatient && ctx.patientName && id === String(ctx.patientId)) return ctx.patientName;
    return `${t("patients.audit.ref")} ${id}`;
  }
  if (key.endsWith("_pt") && isNumber(value)) {
    return `${formatEgp(fromPiasters(Number(value)))} ${t("patients.audit.egp")}`;
  }
  if (key.endsWith("_bp") && isNumber(value)) {
    return `${formatEgp((Number(value) / 100).toFixed(2))}%`;
  }
  const text = String(value);
  if (text === "") return t("patients.audit.empty_value");
  // A timestamp reads as a date and a time on the centre's clock, never as the machine's ISO string.
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(text)) {
    return `${shortDate(cairoDay(text))} ${clockFromIso(text)}`;
  }
  // A stored "HH:mm" - branch hours, a shift's start - reads like the same time on the screen it
  // came from, not as "14:30".
  const bare = parseClock(text);
  if (bare !== null && /^\d{1,2}:\d{2}(:\d{2})?$/.test(text)) return clockText(bare);
  if (ENUM_FIELDS.has(key)) {
    const mapped = enumText(key, text);
    if (mapped) return mapped;
    if (looksLikeCode(text)) return t("patients.audit.val.unknown");
  }
  return text;
}

function changesOf(row: AuditRow, ctx: Ctx): Change[] {
  const after = row.after ?? {};
  const before = row.before ?? {};
  const keys = Array.from(new Set([...Object.keys(after), ...Object.keys(before)])).filter(
    (k) => k !== "id" && JSON.stringify(after[k]) !== JSON.stringify(before[k]),
  );
  return keys
    // A create row lists every column; only the ones that carry a value are changes.
    .filter((k) => !(isEmpty(before[k]) && isEmpty(after[k])))
    .map((k) => ({
      key: k,
      label: label(FIELD, k, t("patients.audit.field.other")),
      before: asText(k, before[k], ctx),
      after: asText(k, after[k], ctx),
    }));
}

/** One change per line, every value isolated so Arabic beside digits or a phone cannot reorder. */
function ChangeList({ row, ctx }: { row: AuditRow; ctx: Ctx }) {
  const changes = changesOf(row, ctx);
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

export function AuditTab({ patient, patientName }: { patient: number; patientName?: string }) {
  const rows = usePatientAudit(patient);
  const ctx: Ctx = { patientId: patient, patientName };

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
                <td><span className="date">{shortDate(cairoDay(row.timestamp))}</span> <span className="num ltr">{clockFromIso(row.timestamp)}</span></td>
                <td>
                  {row.actor_name || row.actor_employee_id || "—"}
                  {row.role_name || row.role_at_time ? (
                    <span className="muted"> · {row.role_name || row.role_at_time}</span>
                  ) : null}
                </td>
                <td>{label(ACTION, row.action, t("patients.audit.action.other"))}</td>
                <td>{label(ENTITY, row.object_type, t("patients.audit.entity.other"))}</td>
                <td className="caption muted">
                  <ChangeList row={row} ctx={ctx} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
