import { http } from "../../lib/http";
import type { ChartData, Dentition, ToothCondition, ToothEntry, TreatmentPlan } from "./types";

export const chartKeys = {
  one: (patient: number, dentition: Dentition) => ["chart", patient, dentition] as const,
};

export const fetchChart = (patient: number, dentition: Dentition) =>
  http.get<ChartData>(`/patients/${patient}/chart/?dentition=${dentition}`);

export const addEntry = (
  patient: number,
  body: { dentition: Dentition; tooth: string; procedure_type: number; status?: string; plan?: number },
) => http.post<ToothEntry>(`/patients/${patient}/chart/entries/`, body);

export const setEntryStatus = (entry: number, status: string) =>
  http.patch<ToothEntry>(`/chart/entries/${entry}/`, { status });

export const setToothCondition = (
  patient: number,
  body: { dentition: Dentition; tooth: string; condition: string },
) => http.put<{ condition: ToothCondition | null }>(`/patients/${patient}/chart/tooth/`, body);

export const planKeys = { list: (patient: number) => ["plans", patient] as const };

export const fetchPlans = (patient: number) =>
  http.get<{ count: number; results: TreatmentPlan[] }>(`/patients/${patient}/plans/`);

export const createPlan = (patient: number, body: { title: string; note?: string }) =>
  http.post<TreatmentPlan>(`/patients/${patient}/plans/`, body);

export const acceptPlan = (plan: number) =>
  http.post<TreatmentPlan>(`/plans/${plan}/accept/`, {});
