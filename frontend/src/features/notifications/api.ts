import { http } from "../../lib/http";
import type { NotificationPage } from "./notice";

export type { NotificationPage, NotificationRow } from "./notice";
export { notificationKeys } from "./notice";

export const fetchNotifications = (cursor?: string) =>
  http.get<NotificationPage>(`/notifications/${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);

/** One request for every unread notice. The per-notice endpoint stays for marking a single one. */
export const markAllNotificationsRead = () =>
  http.post<{ marked: number }>("/notifications/read-all/");

export const markNotificationRead = (id: number) =>
  http.post<{ id: number; read_at: string | null }>(`/notifications/${id}/read/`);
