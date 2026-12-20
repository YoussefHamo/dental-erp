import { t } from "../i18n";

export type AppointmentStatusCode =
  | "booked"
  | "confirmed"
  | "arrived"
  | "in_progress"
  | "completed"
  | "no_show"
  | "cancelled"
  | "postponed";

export const ALL_STATUSES: AppointmentStatusCode[] = [
  "booked",
  "confirmed",
  "arrived",
  "in_progress",
  "completed",
  "no_show",
  "cancelled",
  "postponed",
];

export function statusLabel(status: AppointmentStatusCode): string {
  switch (status) {
    case "booked":
      return t("statusBooked");
    case "confirmed":
      return t("statusConfirmed");
    case "arrived":
      return t("statusArrived");
    case "in_progress":
      return t("statusInProgress");
    case "completed":
      return t("statusCompleted");
    case "no_show":
      return t("statusNoShow");
    case "cancelled":
      return t("statusCancelled");
    case "postponed":
      return t("statusPostponed");
  }
}

export function StatusBadge({ status }: { status: AppointmentStatusCode }) {
  return <span className={`status-badge status-${status}`}>{statusLabel(status)}</span>;
}
