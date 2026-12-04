import { t } from "../../../i18n";
import type { ApprovalStatus } from "../types";

/** Spec 04's claim colours: blue waiting, yellow partial, green approved, red rejected. */
const PILL: Record<ApprovalStatus, string> = {
  requested: "pill--info",
  partial: "pill--warn",
  approved: "pill--success",
  rejected: "pill--danger",
  canceled: "pill--neutral",
};

const LABEL: Record<ApprovalStatus, Parameters<typeof t>[0]> = {
  requested: "approvals.status.requested",
  partial: "approvals.status.partial",
  approved: "approvals.status.approved",
  rejected: "approvals.status.rejected",
  canceled: "approvals.status.canceled",
};

export function ClaimPill({ status }: { status: ApprovalStatus }) {
  return <span className={`pill ${PILL[status]}`}>{t(LABEL[status])}</span>;
}
