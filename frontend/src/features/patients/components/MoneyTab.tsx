import { useState } from "react";
import { shortDate } from "../../../lib/format";
import { Link } from "react-router-dom";

import { t } from "../../../i18n";
import { billStateKey } from "../../billing/billState";
import { useMe } from "../../auth/hooks";
import { Balance } from "../../billing/components/Balance";
import { BillFromChart } from "../../billing/components/BillFromChart";
import { DepositPanel } from "../../billing/components/DepositPanel";
import { PaymentPanel } from "../../billing/components/PaymentPanel";
import { ReceiptCard, useTakePayment } from "../../billing/components/TakePayment";
import { useCurrentShift, usePatientInvoices } from "../../billing/hooks";
import { formatEgp, toPiasters } from "../../billing/money";
import type { InvoiceRow } from "../../billing/types";
import { Dialog } from "../../appointments/components/Dialog";
import { Icon } from "../../../design-system/Icon";
import type { Patient } from "../types";

/**
 * Tab 8 of the file: this patient's invoices and what is still owed.
 *
 * Reading the table is the file's business; taking the money is the counter's, so the row's
 * تحصيل opens the same payment panel the invoice page uses, in a dialog over the file, and the
 * receipt stays there until it is dismissed (Youssef, 8 Dec). Reception collects where the
 * patient already is instead of being sent to another screen.
 */
export function MoneyTab({ patient }: { patient: Patient }) {
  const me = useMe().data;
  const perms = me?.permissions ?? [];
  const allowed = perms.includes("invoices.read");
  const canPay = perms.includes("payments.take");
  const q = usePatientInvoices(patient.id, allowed);
  const rows = q.data ?? [];
  // A bill on this file belongs to a branch; the drawer is that branch's drawer.
  const shift = useCurrentShift(rows[0]?.branch.id);
  const openShift = Boolean(shift.data);
  const pay = useTakePayment();
  const [target, setTarget] = useState<InvoiceRow | null>(null);
  const [paid, setPaid] = useState(false);

  if (!allowed) return <p className="pt-pad" role="status">{t("pt.money.denied")}</p>;
  if (q.isPending) return <p className="pt-pad" role="status">{t("common.loading")}</p>;
  if (q.isError) return <p className="pt-pad" role="alert">{t("common.generic_error")}</p>;

  const close = () => {
    setTarget(null);
    setPaid(false);
    pay.reset();
  };

  /** Why this bill cannot be collected from here, in the words the rest of the app already uses. */
  const refusal = (r: InvoiceRow): string => {
    if (!openShift) return t("bill.shift_needed");
    if (r.status !== "issued") return t("pt.money.collect_not_issued");
    if (toPiasters(r.remaining) <= 0) return t("bill.settled");
    return "";
  };

  const collect = async () => {
    if (!target) return;
    const done = await pay.take(target.id, toPiasters(target.remaining));
    if (done) setPaid(true);
  };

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
            {rows.map((r) => {
              const why = canPay ? refusal(r) : "";
              return (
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
                  <td>
                    {t(billStateKey(r))}
                    {canPay && (
                      <div className="collect-cell">
                        <button className="btn btn--glass btn--sm" type="button" disabled={Boolean(why)} onClick={() => setTarget(r)}>{t("bill.collect")}</button>
                        {/* A disabled button that does not say why is a dead end: the reason sits under it. */}
                        {why && <span className="caption muted">{why}</span>}
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {target && (
        <Dialog title={`${t("bill.collect")} · ${target.number ?? t("bill.no_number")}`} onClose={close}>
          {!openShift ? (
            <p className="lock-note" role="alert"><Icon name="lock" /><span>{t("bill.shift_needed")} <Link to="/shift">{t("bill.nav_shift")}</Link></span></p>
          ) : paid ? (
            <ReceiptCard invoiceId={target.id} paymentId={undefined} onClose={close} />
          ) : (
            <>
              <p className="caption muted">{`${t("bill.remaining")}: ${formatEgp(target.remaining)}`}</p>
              <PaymentPanel value={pay.pay} onChange={pay.setPay} remainingPt={toPiasters(target.remaining)}>
                {/* The panel already says the amount is over what is left, under the field, as
                    it is typed. Repeating the same sentence here printed it twice on one refusal
                    (reviewer, 8 Dec), so the shared error only speaks when the panel does not. */}
                {pay.error && pay.error !== t("bill.err.over_remaining") && (
                  <p className="lock-note" role="alert">{pay.error}</p>
                )}
              </PaymentPanel>
              <button className="btn btn--glass btn--lg btn--block" type="button" disabled={pay.busy || !pay.pay.amount.trim()} onClick={collect}>{t("bill.collect")}</button>
            </>
          )}
        </Dialog>
      )}
    </div>
  );
}
