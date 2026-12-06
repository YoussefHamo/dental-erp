import { http } from "../../lib/http";
import type { Appointment, BookingSource, DaySchedule, SlotBody, Status } from "./types";

/** The view is part of the key: the same day narrowed to a counter is a different day's columns. */
export const scheduleKey = (branch: number, day: string, counter?: string | null) =>
  ["schedule", branch, day, counter ?? "shift"] as const;

/** `counter` is a counter id or "all"; left out, the server uses the counter on the person's shift. */
export const fetchSchedule = (branch: number, day: string, counter?: string | null) =>
  http.get<DaySchedule>(
    `/schedule/?date=${day}&branch=${branch}${counter ? `&counter=${encodeURIComponent(counter)}` : ""}`,
  );
export const fetchPatientAppointments = (patient: number) =>
  http.get<{ count: number; limit: number; results: Appointment[] }>(`/patients/${patient}/appointments/`);
export const createAppointment = (b: SlotBody & { patient: number; reason: string; notes?: string; source?: BookingSource }) =>
  http.post<Appointment>("/appointments/", b);
export const updateAppointment = (id: number, b: Partial<SlotBody> & { reason?: string; notes?: string }) =>
  http.patch<Appointment>(`/appointments/${id}/`, b);
export const setStatus = (id: number, status: Status) =>
  http.post<Appointment>(`/appointments/${id}/status/`, { status });
export const postponeAppointment = (id: number, b: { start: string; end: string; doctor?: number }) =>
  http.post<{ postponed: Appointment; replacement: Appointment }>(`/appointments/${id}/postpone/`, b);
export const addWaiting = (b: { patient: number; date: string; note?: string }) =>
  http.post<unknown>("/waitlist/", b);
export const removeWaiting = (id: number) => http.delete<void>(`/waitlist/${id}/`);
export const promoteWaiting = (id: number, b: SlotBody & { reason?: string }) =>
  http.post<Appointment>(`/waitlist/${id}/promote/`, b);
