export type CrmChannel = "call" | "whatsapp" | "page" | "social";
export type CrmDirection = "in" | "out";
export type CrmOutcome = "booking" | "complaint" | "inquiry" | "follow_up";

export interface CrmPerson {
  id: number;
  full_name: string;
}

export interface CrmContact {
  id: number;
  branch: { id: number; code: string };
  patient: { id: number; full_name: string; file_number: string; phone: string };
  channel: CrmChannel;
  direction: CrmDirection;
  outcome: CrmOutcome;
  note: string;
  appointment: number | null;
  complaint: number | null;
  created_by: CrmPerson | null;
  created_at: string | null;
}

export interface CrmContactPage {
  date: string;
  branch: { id: number; code: string };
  results: CrmContact[];
}

export interface CrmComplaint {
  id: number;
  branch: { id: number; code: string };
  patient: { id: number; full_name: string; file_number: string; phone: string };
  channel: CrmChannel;
  subject: string;
  status: "open" | "handled" | "closed";
  opened_by: CrmPerson | null;
  handled_by: CrmPerson | null;
  resolution: string;
  created_at: string | null;
  handled_at: string | null;
  closed_at: string | null;
}

export interface CrmComplaintPage {
  branch: { id: number; code: string };
  results: CrmComplaint[];
}

/** The day's three counts (docs/spec/crm.md): contacts per person per channel, the bookings that
 *  came through the CRM, and the complaints still open. Nothing else. */
export interface CrmToday {
  date: string;
  branch: { id: number; code: string };
  contacts: { staff: CrmPerson | null; channel: CrmChannel; count: number }[];
  bookings: { count: number; call_centre: number; moderation: number };
  open_complaints: number;
}
