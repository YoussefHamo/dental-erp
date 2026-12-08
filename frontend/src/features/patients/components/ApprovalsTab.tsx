import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { shortDate } from "../../../lib/format";
import { fromPiasters, toPiasters } from "../../billing/money";
import { usePatientApprovals } from "../../insurance/hooks";
import type { ApprovalRow } from "../../insurance/types";

/** The status words the approvals screens already use, so a row reads the same everywhere. */
const STATUS_KEY = {
  requested: "approvals.status.requested",
  partial: "approvals.status.partial",
  approved: "approvals.status.approved",
  rejected: "approvals.status.rejected",
  canceled: "approvals.status.canceled",
} as const;

/**
 * The company's approvals for this patient, one row per procedure (Youssef, 8 Dec).
 *
 * Everything here is read, never typed: the approval the system already records carries the
 * company, its state and the amount it approved, and the entry behind it carries the procedure's
 * price and the patient's frozen share. The company's share is the approved amount, so it is shown
 * once, under "الموافق عليه", and the row adds up: price = approved + the patient's share.
 *
 * The patient's own money lives on his statement; what the company pays never does.
 */
/**
 * What the company side of the row reads, and what is left for the patient.
 *
 * A row the company has not answered yet carries no approved figure, and a dash beside the full
 * price broke the reading the tab makes: price = what the company carries + what the patient
 * carries. On those rows the figure shown is the amount that was asked for, and the patient's side
 * is what is left of the price after it. A rejected row carries nothing, so the patient carries the
 * price; an approved one reads the two figures the decision itself produced (reviewer, 8 Dec).
 *
 * The unanswered row deliberately reads differently from the API: the API reports what the company
 * has committed, which on an unanswered row is nothing (so the patient carries the whole price),
 * while the row reads what was asked so that price = company + patient holds on screen. That is a
 * choice, not a bug (Main, 8 Dec).
 */
function sides(row: ApprovalRow): { approved: string; patient: string } {
  if (row.status === "approved" || row.status === "partial") {
    // `company_amount`, never `approved_amount`: a percentage answer leaves `approved_amount`
    // null, and reading it blind put 0.00 against a 2,080.00 price on the live host
    // (MI-000013, row 15). `company_amount` carries the same money the bill and the claim read.
    return { approved: row.company_amount, patient: row.patient_amount };
  }
  if (row.status === "rejected") return { approved: "0.00", patient: row.total_amount };
  const asked = toPiasters(row.requested_amount);
  return {
    approved: row.requested_amount,
    patient: fromPiasters(Math.max(0, toPiasters(row.total_amount) - asked)),
  };
}

export function ApprovalsTab({ patient }: { patient: number }) {
  const rows = usePatientApprovals(patient);
  const data = rows.data ?? [];

  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">
          <Icon name="shield" /> {t("patients.tab.approvals")}
        </div>
        <div className="spacer" />
        <span className="caption muted">{t("patients.approvals.hint")}</span>
      </div>
      {rows.isError ? (
        <p className="caption muted">{t("patients.approvals.load_error")}</p>
      ) : data.length === 0 ? (
        <p className="caption muted">{t("patients.approvals.empty")}</p>
      ) : (
        <table className="lines">
          <thead>
            <tr>
              <th>{t("patients.approvals.col_procedure")}</th>
              <th>{t("patients.approvals.col_tooth")}</th>
              <th>{t("patients.approvals.col_date")}</th>
              <th>{t("patients.approvals.col_company")}</th>
              <th>{t("patients.approvals.col_price")}</th>
              <th>{t("patients.approvals.col_approved")}</th>
              <th>{t("patients.approvals.col_patient")}</th>
              <th>{t("approvals.status")}</th>
            </tr>
          </thead>
          <tbody>
            {data.map((row) => {
              const side = sides(row);
              return (
              <tr key={row.id}>
                <td>{row.procedure}</td>
                <td className="cell-num">{row.tooth}</td>
                <td className="date">{shortDate((row.decided_at ?? row.sent_at).slice(0, 10))}</td>
                <td>{row.company.name}</td>
                <td className="cell-num">{row.total_amount}</td>
                <td className="cell-num">{side.approved}</td>
                <td className="cell-num">{side.patient}</td>
                <td>{t(STATUS_KEY[row.status])}</td>
              </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
