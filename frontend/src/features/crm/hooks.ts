import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { createPatient, fetchPatients } from "../patients/api";
import { complaintsOf, contactsOf, handleComplaint, logContact, openComplaint, todayOf } from "./api";
import type { CrmContactPage, CrmToday } from "./types";

export const crmKeys = {
  contacts: (branch: number, day: string) => ["crm", "contacts", branch, day] as const,
  complaints: (branch: number) => ["crm", "complaints", branch] as const,
  today: (branch: number, day: string) => ["crm", "today", branch, day] as const,
};

export const useContacts = (branch: number | undefined, day: string) =>
  useQuery<CrmContactPage>({
    queryKey: crmKeys.contacts(branch ?? 0, day),
    queryFn: () => contactsOf(branch as number, day),
    enabled: Boolean(branch),
    retry: false,
  });

/** The report: counted on the server, so the number is the branch's, not this screen's. */
export const useToday = (branch: number | undefined, day: string) =>
  useQuery<CrmToday>({
    queryKey: crmKeys.today(branch ?? 0, day),
    queryFn: () => todayOf(branch as number, day),
    enabled: Boolean(branch),
    retry: false,
  });

export const useComplaints = (branch: number | undefined, enabled = true) =>
  useQuery({
    queryKey: crmKeys.complaints(branch ?? 0),
    queryFn: () => complaintsOf(branch as number),
    enabled: Boolean(branch) && enabled,
    retry: false,
  });

export function useLogContact() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: logContact,
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["crm"] });
    },
  });
}

/** The patient the caller names: found by name or phone, never guessed. */
export const usePatientSearch = (q: string, enabled: boolean) =>
  useQuery({
    queryKey: ["patients", "list", q],
    queryFn: () => fetchPatients(q),
    enabled,
    retry: false,
  });

export function useCreatePatient() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: createPatient,
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["patients"] });
    },
  });
}

export function useComplaintActions() {
  const qc = useQueryClient();
  const done = () => {
    qc.invalidateQueries({ queryKey: ["crm"] });
  };
  const open = useMutation({ mutationFn: openComplaint, onSettled: done });
  const handle = useMutation({
    mutationFn: ({ id, resolution }: { id: number; resolution: string }) =>
      handleComplaint(id, resolution),
    onSettled: done,
  });
  return { open, handle };
}
