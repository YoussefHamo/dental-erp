import { http } from "../../lib/http";

/** One notice, as the bell reads it (spec 03). */
export interface NotificationRow {
  id: number;
  kind: string;
  title_ar: string;
  body_ar: string;
  object_type: string;
  object_id: string;
  created_at: string;
  read: boolean;
}

export interface NotificationPage {
  unread: number;
  results: NotificationRow[];
}

export const fetchNotifications = () => http.get<NotificationPage>("/notifications/");

export const markNotificationRead = (id: number) =>
  http.post<{ id: number; read_at: string | null }>(`/notifications/${id}/read/`);

export const notificationKeys = { all: ["notifications"] as const };

/** Where a notice points, when the thing it is about has a screen.
 *
 * A new notice type has to add its link here: without one the row still marks itself read, and it
 * goes nowhere. Today every notice in the system is an undo request, so nothing falls back yet -
 * the day someone adds a second kind, this is the line they have to touch.
 */
export function notificationLink(row: NotificationRow): string | null {
  if (row.object_type === "chart.UndoRequest") return "/undos";
  if (row.object_type === "appointment") return "/appointments";
  if (row.object_type === "patient") return `/patients/${row.object_id}`;
  if (row.object_type === "invoice") return `/invoices/${row.object_id}`;
  return null;
}
