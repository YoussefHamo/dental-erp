/** Mirrors apps/appointments/api/serializers.py. */
export const STATUSES = [
  "booked", "confirmed", "arrived", "progress", "done", "noshow", "cancelled", "postponed",
] as const;
export type Status = (typeof STATUSES)[number];

export interface PatientRef { id: number; full_name: string; file_number: string; phone: string }
export interface Appointment {
  id: number;
  patient: PatientRef;
  doctor: { id: number; full_name: string };
  branch: { id: number; code: string };
  start: string;
  end: string;
  reason: string;
  status: Status;
  notes: string;
}
export interface DoctorHours {
  start: string; end: string; break_start: string | null; break_end: string | null; clinic_number: number | null;
}
export interface DoctorColumn { id: number; full_name: string; hours: DoctorHours | null }
export interface WaitEntry {
  id: number; position: number; patient: PatientRef; preferred_doctor: number | null; note: string; since: string;
}
export interface DaySchedule {
  date: string;
  branch: { id: number; code: string };
  /** The lengths this branch books. The calendar offers these and nothing else. */
  durations: number[];
  doctors: DoctorColumn[];
  appointments: Appointment[];
  waiting_count: number;
  waiting: WaitEntry[];
}
export interface SlotBody { doctor: number; start: string; end: string }
