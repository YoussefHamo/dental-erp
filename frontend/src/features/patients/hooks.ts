import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import {
  clinicalKeys,
  createConsent,
  createPatient,
  createPrescription,
  deleteXray,
  fetchConsents,
  fetchPatient,
  fetchPatientAudit,
  fetchPatients,
  fetchPrescriptions,
  fetchXrays,
  patientKeys,
  updatePatient,
  uploadXray,
  xrayFileUrl,
  xrayOriginalUrl,
} from "./api";
import type { ConsentRow, DrugRow, PrescriptionRow, XrayRow } from "./clinicalTypes";
import type { Patient, PatientPage, PatientPayload } from "./types";

function cursorOf(next: string | null): string | undefined {
  if (!next) return undefined;
  return new URL(next, window.location.origin).searchParams.get("cursor") ?? undefined;
}

/** The search in flight, so a new keystroke cancels it instead of letting it land late. */
let searchInFlight: AbortController | null = null;

export function usePatientSearch(q: string) {
  const term = q.trim();
  return useInfiniteQuery<PatientPage, ApiError, { pages: PatientPage[] }, readonly unknown[], string | undefined>({
    queryKey: patientKeys.list(term),
    queryFn: ({ pageParam }) => {
      if (pageParam === undefined) searchInFlight?.abort(); // a first page replaces the last search
      const controller = new AbortController();
      searchInFlight = controller;
      return fetchPatients(term, pageParam, controller.signal);
    },
    // One letter matches most of the branch: the search waits for the second character.
    enabled: term.length !== 1,
    initialPageParam: undefined,
    getNextPageParam: (last) => cursorOf(last.next),
    staleTime: 10_000,
    retry: false,
  });
}

export function usePatient(id: number) {
  return useQuery<Patient, ApiError>({
    queryKey: patientKeys.detail(id),
    queryFn: () => fetchPatient(id),
    retry: false,
  });
}

export function useCreatePatient() {
  const qc = useQueryClient();
  return useMutation<Patient, ApiError, PatientPayload>({
    mutationFn: createPatient,
    onSuccess: (p) => {
      qc.setQueryData(patientKeys.detail(p.id), p);
      void qc.invalidateQueries({ queryKey: ["patients", "list"] });
    },
  });
}

export function useUpdatePatient(id: number) {
  const qc = useQueryClient();
  return useMutation<Patient, ApiError, PatientPayload>({
    mutationFn: (body) => updatePatient(id, body),
    onSuccess: (p) => {
      qc.setQueryData(patientKeys.detail(id), p);
      void qc.invalidateQueries({ queryKey: ["patients", "list"] });
    },
  });
}

export { xrayFileUrl, xrayOriginalUrl };

export function useXrays(patient: number) {
  return useQuery<{ results: XrayRow[] }, ApiError>({
    queryKey: clinicalKeys.xrays(patient),
    queryFn: () => fetchXrays(patient),
    retry: false,
  });
}

export function useUploadXray(patient: number) {
  const qc = useQueryClient();
  return useMutation<XrayRow, ApiError, FormData>({
    mutationFn: (form) => uploadXray(patient, form),
    onSuccess: () => void qc.invalidateQueries({ queryKey: clinicalKeys.xrays(patient) }),
  });
}

export function useDeleteXray(patient: number) {
  const qc = useQueryClient();
  return useMutation<{ deleted: boolean }, ApiError, { docId: number; reason: string }>({
    mutationFn: ({ docId, reason }) => deleteXray(patient, docId, reason),
    onSuccess: () => void qc.invalidateQueries({ queryKey: clinicalKeys.xrays(patient) }),
  });
}

export function usePrescriptions(patient: number) {
  return useQuery<{ results: PrescriptionRow[] }, ApiError>({
    queryKey: clinicalKeys.prescriptions(patient),
    queryFn: () => fetchPrescriptions(patient),
    retry: false,
  });
}

export function useCreatePrescription(patient: number) {
  const qc = useQueryClient();
  return useMutation<
    PrescriptionRow,
    ApiError,
    { issued_on: string; notes?: string; drugs: DrugRow[] }
  >({
    mutationFn: (body) => createPrescription(patient, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: clinicalKeys.prescriptions(patient) }),
  });
}

export function useConsents(patient: number) {
  return useQuery<{ results: ConsentRow[] }, ApiError>({
    queryKey: clinicalKeys.consents(patient),
    queryFn: () => fetchConsents(patient),
    retry: false,
  });
}

export function useCreateConsent(patient: number) {
  const qc = useQueryClient();
  return useMutation<ConsentRow, ApiError, FormData>({
    mutationFn: (form) => createConsent(patient, form),
    onSuccess: () => void qc.invalidateQueries({ queryKey: clinicalKeys.consents(patient) }),
  });
}

export function usePatientAudit(patient: number, enabled = true) {
  return useQuery<{ results: import("./clinicalTypes").AuditRow[] }, ApiError>({
    queryKey: clinicalKeys.audit(patient),
    queryFn: () => fetchPatientAudit(patient),
    enabled,
    retry: false,
  });
}
