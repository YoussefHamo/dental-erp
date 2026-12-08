/** The medical file's clinical documents: x-rays, prescriptions, consents and the patient audit. */

export interface Page<T> {
  results: T[];
  next: string | null;
  previous: string | null;
}

export interface XrayRow {
  id: number;
  name: string;
  mime_type: string;
  size_bytes: number;
  taken_on: string | null;
  note: string;
  uploaded_by: string;
  uploaded_at: string;
  /** What the document is: the letter is the only way a transfer is told apart from an x-ray. */
  kind?: "imaging" | "approval_letter" | "transfer_letter" | "other";
  /** What the file itself is, whatever the document says. */
  file_kind?: "image" | "pdf" | "dicom";
  dicom?: {
    modality: string;
    study_date: string;
    body_part: string;
    device: string;
    number_of_frames: number;
  } | null;
}

export interface DrugRow {
  name: string;
  dose: string;
  frequency: string;
  duration: string;
  instructions: string;
}

export interface PrescriptionRow {
  id: number;
  patient: number;
  patient_name: string;
  file_number: string;
  issued_on: string;
  doctor: string;
  notes: string;
  drugs: DrugRow[];
}

export interface ConsentRow {
  id: number;
  patient: number;
  /** Whose consent it is: the printed sheet carries both (Main, 5 Dec). */
  patient_name: string;
  file_number: string;
  procedure: string;
  text_agreed: string;
  signed_on: string;
  taken_by: string;
  version: number;
  supersedes: number | null;
  signature_url: string;
}

export interface AuditRow {
  id: number;
  timestamp: string;
  actor_employee_id: string | null;
  actor_name: string | null;
  role_at_time: string;
  role_name: string;
  branch_code: string | null;
  action: string;
  object_type: string;
  object_id: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  reason: string;
}
