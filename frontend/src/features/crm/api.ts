import { http } from "../../lib/http";
import type {
  CrmChannel,
  CrmComplaint,
  CrmComplaintPage,
  CrmContact,
  CrmContactPage,
  CrmDirection,
  CrmOutcome,
  CrmToday,
} from "./types";

/** The branch is always explicit: the CRM is one branch's log, never the centre's. */
export const contactsOf = (branch: number, day?: string) =>
  http.get<CrmContactPage>(`/crm/contacts/?branch=${branch}${day ? `&date=${day}` : ""}`);

export const logContact = (body: {
  patient: number;
  channel: CrmChannel;
  direction: CrmDirection;
  outcome: CrmOutcome;
  note?: string;
  branch?: number;
  appointment?: number | null;
  complaint?: number | null;
}) => http.post<CrmContact>("/crm/contacts/", body);

export const todayOf = (branch: number, day?: string) =>
  http.get<CrmToday>(`/crm/today/?branch=${branch}${day ? `&date=${day}` : ""}`);

export const complaintsOf = (branch: number, status?: string) =>
  http.get<CrmComplaintPage>(`/crm/complaints/?branch=${branch}${status ? `&status=${status}` : ""}`);

export const openComplaint = (body: {
  patient: number;
  channel: CrmChannel;
  subject: string;
  branch?: number;
}) => http.post<CrmComplaint>("/crm/complaints/", body);

export const handleComplaint = (id: number, resolution: string) =>
  http.post<CrmComplaint>(`/crm/complaints/${id}/handle/`, { resolution });

export const closeComplaint = (id: number) =>
  http.post<CrmComplaint>(`/crm/complaints/${id}/close/`, {});
