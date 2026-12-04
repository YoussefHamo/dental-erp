import { http } from "../../lib/http";
import type { Patient, PatientPage, PatientPayload } from "./types";

export const patientKeys = {
  all: ["patients"] as const,
  list: (q: string) => ["patients", "list", q] as const,
  detail: (id: number) => ["patients", "detail", id] as const,
};

export function fetchPatients(q: string, cursor?: string) {
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (cursor) params.set("cursor", cursor);
  const qs = params.toString();
  return http.get<PatientPage>(`/patients/${qs ? `?${qs}` : ""}`);
}
export const fetchPatient = (id: number) => http.get<Patient>(`/patients/${id}/`);
export const createPatient = (body: PatientPayload) => http.post<Patient>("/patients/", body);
export const updatePatient = (id: number, body: PatientPayload) =>
  http.patch<Patient>(`/patients/${id}/`, body);
