import { http } from "../../lib/http";
import type { NotificationPage } from "./notice";

export type { NotificationPage, NotificationRow } from "./notice";
export { notificationKeys } from "./notice";

export const fetchNotifications = () => http.get<NotificationPage>("/notifications/");

export const markNotificationRead = (id: number) =>
  http.post<{ id: number; read_at: string | null }>(`/notifications/${id}/read/`);
