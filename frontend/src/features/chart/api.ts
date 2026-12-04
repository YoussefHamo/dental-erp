import { http } from "../../lib/http";
import type { ChartData, Dentition, ToothCondition, ToothEntry } from "./types";

export const chartKeys = {
  one: (patient: number, dentition: Dentition) => ["chart", patient, dentition] as const,
};

export const fetchChart = (patient: number, dentition: Dentition) =>
  http.get<ChartData>(`/patients/${patient}/chart/?dentition=${dentition}`);

export const addEntry = (
  patient: number,
  body: { dentition: Dentition; tooth: string; procedure_type: number; status?: string },
) => http.post<ToothEntry>(`/patients/${patient}/chart/entries/`, body);

export const setEntryStatus = (entry: number, status: string) =>
  http.patch<ToothEntry>(`/chart/entries/${entry}/`, { status });

export const setToothCondition = (
  patient: number,
  body: { dentition: Dentition; tooth: string; condition: string },
) => http.put<{ condition: ToothCondition | null }>(`/patients/${patient}/chart/tooth/`, body);
