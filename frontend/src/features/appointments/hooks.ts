import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { AppointmentStatusCode } from "../../design-system/StatusBadge";
import {
  addWaitlistApi,
  appointmentKeys,
  changeStatusApi,
  createAppointmentApi,
  createClinicApi,
  createPatientApi,
  deleteAppointmentApi,
  fetchBranchSettingsApi,
  fetchDaySchedule,
  promoteWaitlistApi,
  removeWaitlistApi,
  saveBranchHoursApi,
  saveDoctorScheduleApi,
  searchPatientsApi,
  updateAppointmentApi,
  updateClinicApi,
} from "./api";
import type { BranchHoursItem } from "./types";

export function useDaySchedule(branchId: number, date: string) {
  return useQuery({
    queryKey: appointmentKeys.day(branchId, date),
    queryFn: () => fetchDaySchedule(branchId, date),
    enabled: branchId > 0,
    refetchInterval: 20_000,
    refetchOnWindowFocus: false,
  });
}

export function usePatientSearch(branchId: number, q: string, enabled = true) {
  return useQuery({
    queryKey: appointmentKeys.patients(branchId, q),
    queryFn: () => searchPatientsApi(branchId, q),
    enabled: enabled && branchId > 0,
    staleTime: 10_000,
  });
}

export function useCreatePatient(branchId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: createPatientApi,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["patients", "search", branchId] });
    },
  });
}

export function useCreateAppointment(branchId: number, date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: createAppointmentApi,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.day(branchId, date) });
      void qc.invalidateQueries({ queryKey: ["appointments", "day", branchId] });
    },
  });
}

export function useUpdateAppointment(branchId: number, date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: number;
      payload: {
        doctor?: number;
        clinic?: number | null;
        starts_at?: string;
        duration_minutes?: number;
        notes?: string;
      };
    }) => updateAppointmentApi(id, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.day(branchId, date) });
      void qc.invalidateQueries({ queryKey: ["appointments", "day", branchId] });
    },
  });
}

export function useDeleteAppointment(branchId: number, date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: deleteAppointmentApi,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.day(branchId, date) });
    },
  });
}

export function useChangeStatus(branchId: number, date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      status,
      postponed_to,
      notes,
    }: {
      id: number;
      status: AppointmentStatusCode;
      postponed_to?: string | null;
      notes?: string;
    }) => changeStatusApi(id, { status, postponed_to, notes }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.day(branchId, date) });
    },
  });
}

export function useAddWaitlist(branchId: number, date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: addWaitlistApi,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.day(branchId, date) });
    },
  });
}

export function useRemoveWaitlist(branchId: number, date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: removeWaitlistApi,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.day(branchId, date) });
    },
  });
}

export function usePromoteWaitlist(branchId: number, date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: number;
      payload: { doctor: number; clinic: number | null; starts_at: string; duration_minutes: number };
    }) => promoteWaitlistApi(id, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.day(branchId, date) });
    },
  });
}

export function useBranchSettings(branchId: number) {
  return useQuery({
    queryKey: appointmentKeys.settings(branchId),
    queryFn: () => fetchBranchSettingsApi(branchId),
    enabled: branchId > 0,
  });
}

export function useSaveBranchHours(branchId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: BranchHoursItem) => saveBranchHoursApi(branchId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.settings(branchId) });
      void qc.invalidateQueries({ queryKey: ["appointments", "day", branchId] });
    },
  });
}

export function useCreateClinic(branchId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { name: string; display_order: number; is_active: boolean }) =>
      createClinicApi(branchId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.settings(branchId) });
      void qc.invalidateQueries({ queryKey: ["appointments", "day", branchId] });
    },
  });
}

export function useUpdateClinic(branchId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      clinicId,
      payload,
    }: {
      clinicId: number;
      payload: { name: string; display_order: number; is_active: boolean };
    }) => updateClinicApi(branchId, clinicId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.settings(branchId) });
      void qc.invalidateQueries({ queryKey: ["appointments", "day", branchId] });
    },
  });
}

export function useSaveDoctorSchedule(branchId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      doctor: number;
      weekday: number;
      clinic: number | null;
      start_time: string;
      end_time: string;
      break_start: string | null;
      break_end: string | null;
    }) => saveDoctorScheduleApi(branchId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: appointmentKeys.settings(branchId) });
      void qc.invalidateQueries({ queryKey: ["appointments", "day", branchId] });
    },
  });
}
