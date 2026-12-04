/** Mirrors apps/chart/api/serializers.py. */
export type Dentition = "permanent" | "primary";
export type ChartView = "side" | "top";

export interface ProcedureType {
  id: number;
  code: string;
  name_ar: string;
  color: string;
  sort: number;
}

export interface ToothEntry {
  id: number;
  dentition: Dentition;
  tooth: string;
  procedure_type: ProcedureType;
  surface: string;
  status: string;
  doctor: { id: number; name: string } | null;
  note: string;
  created_at: string;
}

export interface ToothCondition {
  id: number;
  dentition: Dentition;
  tooth: string;
  condition: string;
}

export interface ChartData {
  patient: number;
  dentition: Dentition | null;
  entries: ToothEntry[];
  tooth_conditions: ToothCondition[];
  procedure_types: ProcedureType[];
}

export type PlanStatus = "proposed" | "accepted" | "superseded";

export interface TreatmentPlan {
  id: number;
  title: string;
  status: PlanStatus;
  note: string;
  doctor: { id: number; name: string } | null;
  accepted_at: string | null;
  accepted_by: { id: number; name: string } | null;
  created_at: string;
  entries: ToothEntry[];
  summary: { count: number; teeth: string[]; types: string[] };
}
