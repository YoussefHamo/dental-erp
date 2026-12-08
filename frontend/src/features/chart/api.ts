import { http } from "../../lib/http";
import type {
  ChartData,
  PriorApproval,
  Dentition,
  ToothCondition,
  ToothEntry,
  TreatmentPlan,
  UndoQueueRow,
  UndoRow,
} from "./types";

export const chartKeys = {
  one: (patient: number, dentition: Dentition) => ["chart", patient, dentition] as const,
};

export const fetchChart = (patient: number, dentition: Dentition) =>
  http.get<ChartData>(`/patients/${patient}/chart/?dentition=${dentition}`);

export const addEntry = (
  patient: number,
  body: {
    dentition: Dentition;
    tooth: string;
    procedure_type: number;
    status?: string;
    plan?: number;
    appointment?: number;
    ask_approval?: boolean;
  },
) => http.post<ToothEntry>(`/patients/${patient}/chart/entries/`, body);

export const fetchPriorApproval = (patient: number, tooth: string, procedureType: number) =>
  http.get<PriorApproval>(
    `/patients/${patient}/chart/prior-approval/?tooth=${encodeURIComponent(tooth)}&procedure_type=${procedureType}`,
  );

/** Move a recorded procedure's status. The reason is what the change log keeps, and it is required
 *  when the row carries company money: that exit runs the undo path, which will not move a third
 *  party's money without one (Youssef, 07:53). */
export const setEntryStatus = (entry: number, status: string, reason = "") =>
  http.patch<ToothEntry>(`/chart/entries/${entry}/`, { status, reason });

/** Take a procedure off the chart. A soft delete: the change log keeps what it was, and the reason
 *  is required, because a row that cannot say why it went is the one line nobody can act on later
 *  (reviewer, 8 Dec). */
export const deleteEntry = (entry: number, reason: string) =>
  http.delete<void>(`/chart/entries/${entry}/`, { reason });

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

export const undoKeys = {
  queue: ["undo-requests"] as const,
};

export const requestUndo = (entry: number, reason: string) =>
  http.post<UndoRow>(`/chart/entries/${entry}/undo/`, { reason });

export const fetchUndoRequests = (status = "requested") =>
  http.get<{ results: UndoQueueRow[] }>(`/chart/undo-requests/?status=${status}`);

export const decideUndo = (undo: number, body: { decision: "approve" | "refuse"; note?: string }) =>
  http.post<UndoRow>(`/chart/undo-requests/${undo}/decide/`, body);

export const cancelUndo = (undo: number) =>
  http.post<UndoRow>(`/chart/undo-requests/${undo}/cancel/`, {});
