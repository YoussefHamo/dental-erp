import { http } from "../../lib/http";
import type { Report } from "./types";

export const reportsKey = (start: string, end: string) => ["reports", start, end] as const;

export const fetchReports = (start: string, end: string) =>
  http.get<Report>(`/reports/?start=${start}&end=${end}`);
