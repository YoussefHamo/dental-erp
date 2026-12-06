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
  start: string; end: string; break_start: string | null; break_end: string | null;
  /** The old number label. Only a week saved before clinics were rows reads by it. */
  clinic_number: number | null;
  /** The clinic row this week sits in. Null only on a week saved before clinics were rows. */
  clinic: number | null;
  /** The clinic's name: what the day view shows, because the name is the clinic's identity. */
  clinic_name: string | null;
}
/** A clinic as a row: the name is its identity, never the number. */
export interface ClinicRef { id: number; name: string }
/** A counter: a named group of clinics in one branch. Display organisation, never a booking rule. */
export interface CounterRow { id: number; name: string; sort_order: number; clinic_ids: number[] }
export interface DoctorColumn {
  id: number;
  full_name: string;
  hours: DoctorHours | null;
  /** The 15-minute starts this doctor is already taken at that day, as Cairo wall clocks, from
   *  everywhere they are booked - not only the counter this payload is drawn on. A start in here
   *  is unavailable whatever the day's own appointments say (spec 05, Main 6 Dec). */
  busy: string[];
}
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
  /** The counter the view is drawn on, or null for the whole branch. */
  counter: ClinicRef | null;
  /** Every counter in the branch, in their order, for the row of buttons. */
  counters: CounterRow[];
  /** The counter on this person's open shift, if any: what the screen opens on. */
  my_counter_id: number | null;
  appointments: Appointment[];
  waiting_count: number;
  waiting: WaitEntry[];
}
export interface SlotBody { doctor: number; start: string; end: string }
/** Where a booking came from, when it came through the CRM (docs/spec/crm.md): the call centre or
 *  moderation. Empty for a booking made at the desk. */
export type BookingSource = "call_centre" | "moderation";
