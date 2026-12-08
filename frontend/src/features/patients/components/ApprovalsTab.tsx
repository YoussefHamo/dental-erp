import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { shortDate } from "../../../lib/format";
import { usePatientApprovals } from "../../insurance/hooks";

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
            {data.map((row) => (
              <tr key={row.id}>
                <td>{row.procedure}</td>
                <td className="cell-num">{row.tooth}</td>
                <td className="date">{shortDate((row.decided_at ?? row.sent_at).slice(0, 10))}</td>
                <td>{row.company.name}</td>
                <td className="cell-num">{row.total_amount}</td>
                <td className="cell-num">{row.approved_amount ?? "—"}</td>
                <td className="cell-num">{row.patient_amount}</td>
                <td>{t(STATUS_KEY[row.status])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
