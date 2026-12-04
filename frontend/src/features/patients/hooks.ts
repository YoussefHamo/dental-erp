import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import { createPatient, fetchPatient, fetchPatients, patientKeys, updatePatient } from "./api";
import type { Patient, PatientPage, PatientPayload } from "./types";

function cursorOf(next: string | null): string | undefined {
  if (!next) return undefined;
  return new URL(next, window.location.origin).searchParams.get("cursor") ?? undefined;
}

export function usePatientSearch(q: string) {
  return useInfiniteQuery<PatientPage, ApiError, { pages: PatientPage[] }, readonly unknown[], string | undefined>({
    queryKey: patientKeys.list(q),
    queryFn: ({ pageParam }) => fetchPatients(q, pageParam),
    initialPageParam: undefined,
    getNextPageParam: (last) => cursorOf(last.next),
    staleTime: 10_000,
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
