import type { AppointmentStatusCode } from "../../design-system/StatusBadge";
import { apiFetch } from "../../lib/http";
import type {
  AppointmentItem,
  BranchHoursItem,
  BranchSettings,
  ClinicItem,
  DaySchedule,
  DoctorScheduleItem,
  PatientSummary,
  WaitlistItem,
} from "./types";

export const appointmentKeys = {
  all: ["appointments"] as const,
  day: (branchId: number, date: string) => ["appointments", "day", branchId, date] as const,
  patients: (branchId: number, q: string) => ["patients", "search", branchId, q] as const,
  settings: (branchId: number) => ["appointments", "settings", branchId] as const,
};

export function fetchDaySchedule(branchId: number, date: string): Promise<DaySchedule> {
  return apiFetch<DaySchedule>(
    `/api/v1/appointments/day/?branch=${branchId}&date=${encodeURIComponent(date)}`,
  );
}

export function searchPatientsApi(branchId: number, q: string): Promise<{ results: PatientSummary[] }> {
  return apiFetch<{ results: PatientSummary[] }>(
    `/api/v1/patients/?branch=${branchId}&q=${encodeURIComponent(q)}&limit=15`,
  );
}

export function createPatientApi(payload: {
  branch: number;
  full_name: string;
  phone: string;
  allow_duplicate_phone?: boolean;
}): Promise<PatientSummary> {
  return apiFetch<PatientSummary>("/api/v1/patients/", { method: "POST", body: payload });
}

export function createAppointmentApi(payload: {
  branch: number;
  patient: number;
  doctor: number;
  clinic: number | null;
  starts_at: string;
  duration_minutes: number;
  notes: string;
}): Promise<AppointmentItem> {
  return apiFetch<AppointmentItem>("/api/v1/appointments/", { method: "POST", body: payload });
}

export function updateAppointmentApi(
  id: number,
  payload: {
    doctor?: number;
    clinic?: number | null;
    starts_at?: string;
    duration_minutes?: number;
    notes?: string;
  },
): Promise<AppointmentItem> {
  return apiFetch<AppointmentItem>(`/api/v1/appointments/${id}/`, {
    method: "PATCH",
    body: payload,
  });
}

export function deleteAppointmentApi(id: number): Promise<void> {
  return apiFetch<void>(`/api/v1/appointments/${id}/`, { method: "DELETE" });
}

export function changeStatusApi(
  id: number,
  payload: { status: AppointmentStatusCode; postponed_to?: string | null; notes?: string },
): Promise<AppointmentItem> {
  return apiFetch<AppointmentItem>(`/api/v1/appointments/${id}/status/`, {
    method: "POST",
    body: payload,
  });
}

export function addWaitlistApi(payload: {
  branch: number;
  patient: number;
  doctor: number | null;
  wait_date: string;
  duration_minutes: number;
  notes: string;
}): Promise<WaitlistItem> {
  return apiFetch<WaitlistItem>("/api/v1/waitlist/", { method: "POST", body: payload });
}

export function removeWaitlistApi(id: number): Promise<void> {
  return apiFetch<void>(`/api/v1/waitlist/${id}/`, { method: "DELETE" });
}

export function promoteWaitlistApi(
  id: number,
  payload: { doctor: number; clinic: number | null; starts_at: string; duration_minutes: number },
): Promise<AppointmentItem> {
  return apiFetch<AppointmentItem>(`/api/v1/waitlist/${id}/promote/`, {
    method: "POST",
    body: payload,
  });
}

export function fetchBranchSettingsApi(branchId: number): Promise<BranchSettings> {
  return apiFetch<BranchSettings>(`/api/v1/branches/${branchId}/schedule-settings/`);
}

export function saveBranchHoursApi(
  branchId: number,
  payload: BranchHoursItem,
): Promise<BranchHoursItem> {
  return apiFetch<BranchHoursItem>(`/api/v1/branches/${branchId}/hours/`, {
    method: "PUT",
    body: payload,
  });
}

export function createClinicApi(
  branchId: number,
  payload: { name: string; display_order: number; is_active: boolean },
): Promise<ClinicItem> {
  return apiFetch<ClinicItem>(`/api/v1/branches/${branchId}/clinics/`, {
    method: "POST",
    body: payload,
  });
}

export function updateClinicApi(
  branchId: number,
  clinicId: number,
  payload: { name: string; display_order: number; is_active: boolean },
): Promise<ClinicItem> {
  return apiFetch<ClinicItem>(`/api/v1/branches/${branchId}/clinics/${clinicId}/`, {
    method: "PATCH",
    body: payload,
  });
}

export function saveDoctorScheduleApi(
  branchId: number,
  payload: {
    doctor: number;
    weekday: number;
    clinic: number | null;
    start_time: string;
    end_time: string;
    break_start: string | null;
    break_end: string | null;
  },
): Promise<DoctorScheduleItem> {
  return apiFetch<DoctorScheduleItem>(`/api/v1/branches/${branchId}/doctor-schedules/`, {
    method: "PUT",
    body: payload,
  });
}
