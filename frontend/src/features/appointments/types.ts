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
  /** The hours the branch trades that day (spec 05), or null when it is shut that day.
   *  is_default means the branch has not set its own week yet and the whole day is open. */
  hours: { open: string; close: string; is_default: boolean } | null;
  /** The lengths this branch books. The calendar offers these and nothing else. */
  durations: number[];
  doctors: DoctorColumn[];
  appointments: Appointment[];
  waiting_count: number;
  waiting: WaitEntry[];
}
export interface SlotBody { doctor: number; start: string; end: string }
/** Where a booking came from, when it came through the CRM (docs/spec/crm.md): the call centre or
 *  moderation. Empty for a booking made at the desk. */
export type BookingSource = "call_centre" | "moderation";
