import { http } from "../../lib/http";
import type {
  AuditRow,
  DrugRow,
  Page,
  PrescriptionRow,
  XrayRow,
} from "./clinicalTypes";
import type { Patient, PatientPage, PatientPayload } from "./types";

export const patientKeys = {
  all: ["patients"] as const,
  list: (q: string) => ["patients", "list", q] as const,
  detail: (id: number) => ["patients", "detail", id] as const,
};

export function fetchPatients(q: string, cursor?: string, signal?: AbortSignal) {
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (cursor) params.set("cursor", cursor);
  const qs = params.toString();
  return http.get<PatientPage>(`/patients/${qs ? `?${qs}` : ""}`, signal);
}
export const fetchPatient = (id: number) => http.get<Patient>(`/patients/${id}/`);
export const createPatient = (body: PatientPayload) => http.post<Patient>("/patients/", body);
export const updatePatient = (id: number, body: PatientPayload) =>
  http.patch<Patient>(`/patients/${id}/`, body);

export const clinicalKeys = {
  xrays: (patient: number) => ["patients", "xrays", patient] as const,
  prescriptions: (patient: number) => ["patients", "prescriptions", patient] as const,
  audit: (patient: number) => ["patients", "audit", patient] as const,
};

export const fetchXrays = (patient: number) => http.get<Page<XrayRow>>(`/patients/${patient}/xrays/`);

export const uploadXray = (patient: number, form: FormData) =>
  http.upload<XrayRow>(`/patients/${patient}/xrays/`, form);

export const deleteXray = (patient: number, docId: number, reason: string) =>
  http.post<{ deleted: boolean }>(`/patients/${patient}/xrays/${docId}/delete/`, { reason });

/** The bytes come from the authenticated endpoint, never a static URL. */
export const xrayOriginalUrl = (patient: number, docId: number) =>
  `/api/v1/patients/${patient}/xrays/${docId}/original/`;

export const xrayFileUrl = (patient: number, docId: number) =>
  `/api/v1/patients/${patient}/xrays/${docId}/file/`;

export const fetchPrescriptions = (patient: number) =>
  http.get<Page<PrescriptionRow>>(`/patients/${patient}/prescriptions/`);

export const createPrescription = (
  patient: number,
  body: { issued_on: string; notes?: string; drugs: DrugRow[] },
) => http.post<PrescriptionRow>(`/patients/${patient}/prescriptions/`, body);

export const fetchPatientAudit = (patient: number) =>
  http.get<Page<AuditRow>>(`/patients/${patient}/audit/`);
