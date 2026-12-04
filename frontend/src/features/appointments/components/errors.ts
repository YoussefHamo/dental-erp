import { ApiError } from "../../../lib/http";
import { t, type MessageKey } from "../../../i18n";

const KNOWN: Record<string, MessageKey> = {
  slot_taken: "booking.err.slot_taken",
  outside_working_hours: "booking.err.outside_hours",
  invalid_transition: "booking.err.transition",
  clinical_status_only: "booking.err.clinical",
  already_waiting: "booking.err.already_waiting",
  wrong_day: "booking.err.wrong_day",
  permission_denied: "booking.err.forbidden",
};

/** A refused booking says why, in words the receptionist can act on. */
export function bookingError(e: unknown): string {
  if (e instanceof ApiError) {
    const key = KNOWN[e.code];
    if (key) return t(key);
    if (e.status === 400) return t("booking.err.invalid");
  }
  return t("booking.err.generic");
}
