import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import type { DuplicateDetails } from "../types";

export function duplicateOf(error: unknown): DuplicateDetails | null {
  if (error instanceof ApiError && error.status === 409 && error.code === "duplicate_patient") {
    return error.details as unknown as DuplicateDetails;
  }
  return null;
}

export function saveMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return t("common.generic_error");
  if (error.code === "network_error") return t("common.network");
  if (error.status === 403) return t("patients.err.forbidden");
  if (error.status === 400) return t("patients.err.save");
  return t("common.generic_error");
}
