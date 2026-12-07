import { shortDate } from "../../../lib/format";
import { Link } from "react-router-dom";

import { t } from "../../../i18n";
import { billStateKey } from "../../billing/billState";
import { useMe } from "../../auth/hooks";
import { Balance } from "../../billing/components/Balance";
import { BillFromChart } from "../../billing/components/BillFromChart";
import { DepositPanel } from "../../billing/components/DepositPanel";
import { usePatientInvoices } from "../../billing/hooks";
import { formatEgp } from "../../billing/money";
import type { Patient } from "../types";

/** Tab 8 of the file: this patient's invoices and what is still owed. Read only. */
export function MoneyTab({ patient }: { patient: Patient }) {
  const allowed = useMe().data?.permissions.includes("invoices.read") ?? false;
  const q = usePatientInvoices(patient.id, allowed);
  if (!allowed) return <p className="pt-pad" role="status">{t("pt.money.denied")}</p>;
  if (q.isPending) return <p className="pt-pad" role="status">{t("common.loading")}</p>;
  if (q.isError) return <p className="pt-pad" role="alert">{t("common.generic_error")}</p>;
  const rows = q.data;
  return (
    <div className="pt-body pt-body--scroll pt-body--single">
      <BillFromChart patientId={patient.id} />
      <DepositPanel patientId={patient.id} />
      <div className="card">
        <div className="card__head">
          <div className="card__title">{t("pt.money.title")}</div>
          <div className="spacer" />
          <Link className="btn btn--glass btn--sm" to={`/patients/${patient.id}/statement`}>{t("stmt.open")}</Link>
          <span className="caption muted">{t("pt.money.balance")}</span>
          <b><Balance patientId={patient.id} /></b>
        </div>
        {rows.length >= 200 && <p className="lock-note" role="alert">{t("pt.money.more")}</p>}
        <table className="lines">
          <thead><tr><th>{t("bill.number")}</th><th>{t("bill.date")}</th><th>{t("bill.doctor")}</th><th className="cell-num">{t("bill.due")}</th><th className="cell-num">{t("bill.paid")}</th><th className="cell-num">{t("bill.remaining")}</th><th>{t("bill.status")}</th></tr></thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={7} className="muted">{t("pt.money.empty")}</td></tr>}
            {rows.map((r) => (
              <tr key={r.id}>
                <td>
                  <Link className="ltr num" to={`/invoices/${r.id}`}>{r.number ?? t("bill.no_number")}</Link>
                  {r.company && <span className="muted"> · {r.company.name}</span>}
                  {/* An approved refund nobody paid yet is a promise the clinic made (rule 39). */}
                  {r.pending_refund && (
                    <div className="refund-promise" data-testid="pending-refund">
                      {t("pt.money.refund_pending")} · {formatEgp(r.pending_refund.amount)}
                    </div>
                  )}
                </td>
                <td><span className="date">{shortDate(r.invoice_date)}</span></td>
                <td>{r.doctor.full_name}</td>
                <td className="cell-num">{formatEgp(r.total)}</td>
                <td className="cell-num">{formatEgp(r.paid)}</td>
                <td className="cell-num">{r.status === "issued" ? formatEgp(r.remaining) : "—"}</td>
                <td>{t(billStateKey(r))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
