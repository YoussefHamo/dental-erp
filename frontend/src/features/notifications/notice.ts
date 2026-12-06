/** What a notice is and where it points: the shape the bell reads (spec 03), the query key, and the
 *  two pure helpers a row needs. Kept out of api.ts so components and pages can use them without
 *  reaching around the feature's data layer (eslint no-restricted-imports). */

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
  /** Every unread notice the caller has, not only the ones on this page. */
  unread: number;
  results: NotificationRow[];
  /** Where the next page of older notices starts; absent when this is the last page. */
  next_cursor?: string | null;
}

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
  if (row.object_type === "approval") return "/approvals";
  return null;
}

/** The one icon a notice carries, when its kind says something a title alone does not: a request
 *  waiting, a decision made, a sensitive action applied. A kind with no meaning of its own gets no
 *  icon, rather than a bell repeated under every line. */
export function notificationIcon(row: NotificationRow): string | null {
  switch (row.kind) {
    case "undo_requested":
      return "history";
    case "undo_decided":
      return "info";
    case "undo_applied":
      return "shield";
    default:
      return null;
  }
}
