import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { createPatient, fetchPatient, fetchPatients } from "../patients/api";
import {
  closeComplaint,
  complaintsOf,
  contactsOf,
  handleComplaint,
  logContact,
  openComplaint,
  todayOf,
} from "./api";
import type { CrmContactPage, CrmToday } from "./types";

export const crmKeys = {
  contacts: (branch: number, day: string) => ["crm", "contacts", branch, day] as const,
  complaints: (branch: number, status: string) => ["crm", "complaints", branch, status] as const,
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

export const useComplaints = (branch: number | undefined, status = "open", enabled = true) =>
  useQuery({
    queryKey: crmKeys.complaints(branch ?? 0, status),
    queryFn: () => complaintsOf(branch as number, status),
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

/** The file the server already matched when a new caller turned out to exist: the whole record,
 *  so the desk can take it instead of being sent round the houses by an error. */
export function useExistingPatient() {
  return useMutation({ mutationFn: (id: number) => fetchPatient(id) });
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
  const close = useMutation({ mutationFn: closeComplaint, onSettled: done });
  return { open, handle, close };
}
