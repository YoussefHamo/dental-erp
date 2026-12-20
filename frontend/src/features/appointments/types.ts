import type { AppointmentStatusCode } from "../../design-system/StatusBadge";

export const ALLOWED_DURATIONS = [15, 30, 45, 60, 90, 120] as const;

export interface PatientSummary {
  id: number;
  branch: number;
  branch_code: string;
  file_number: string;
  full_name: string;
  phone: string;
  notes: string;
}

export interface ClinicItem {
  id: number;
  name: string;
  display_order: number;
  is_active: boolean;
}

export interface BranchHoursItem {
  weekday: number;
  is_closed: boolean;
  open_time: string | null;
  close_time: string | null;
}

export interface DoctorScheduleItem {
  id: number;
  doctor: number;
  doctor_name: string;
  weekday: number;
  clinic: number | null;
  clinic_name: string | null;
  start_time: string;
  end_time: string;
  break_start: string | null;
  break_end: string | null;
}

export interface DayDoctor {
  id: number;
  employee_id: string;
  full_name: string;
  schedule: DoctorScheduleItem | null;
}

export interface AppointmentItem {
  id: number;
  branch: number;
  patient: number;
  patient_name: string;
  patient_file_number: string;
  patient_phone: string;
  doctor: number;
  doctor_name: string;
  clinic: number | null;
  clinic_name: string | null;
  starts_at: string;
  ends_at: string;
  duration_minutes: number;
  status: AppointmentStatusCode;
  status_label: string;
  notes: string;
  postponed_to: string | null;
}

export interface WaitlistItem {
  id: number;
  position: number;
  patient: number;
  patient_name: string;
  patient_file_number: string;
  patient_phone: string;
  doctor: number | null;
  doctor_name: string | null;
  wait_date: string;
  duration_minutes: number;
  notes: string;
  created_at: string;
}

export interface DaySchedule {
  branch: { id: number; code: string; name_ar: string };
  date: string;
  branch_hours: BranchHoursItem | null;
  clinics: ClinicItem[];
  doctors: DayDoctor[];
  appointments: AppointmentItem[];
  waitlist: WaitlistItem[];
  freed_slots_count: number;
}

export interface BranchSettings {
  branch: { id: number; code: string; name_ar: string };
  branch_hours: BranchHoursItem[];
  clinics: ClinicItem[];
  doctors: { id: number; employee_id: string; full_name: string }[];
  doctor_schedules: DoctorScheduleItem[];
}
