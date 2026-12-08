import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { Icon } from "../../../design-system/Icon";
import { t, type MessageKey } from "../../../i18n";
import { RECEIPT_ROLL, printSurface } from "../../../lib/print";
import { billError } from "../errors";
import { billingApi as api, useReceipt } from "../hooks";
import { formatEgp, fromPiasters, parseAmountInput, toPiasters } from "../money";
import type { Invoice, PaymentRow } from "../types";
import { emptyPay, type PayState } from "./PaymentPanel";
import { Receipt } from "./Receipt";

/**
 * The money rules every way of taking a payment shares (Youssef, 8 Dec).
 *
 * One place for them, because a payment taken at the counter and a payment taken from the
 * patient's file are the same act: the amount must be readable money, it cannot be more than
 * what is left on the bill, and anything but cash carries its reference.
 */
export function moneyError(pay: PayState, remainingPt: number): string {
  if (pay.amount.trim() && parseAmountInput(pay.amount) === null) return t("bill.bad_amount");
  const amountPt = pay.amount.trim() ? toPiasters(parseAmountInput(pay.amount) ?? "0") : 0;
  if (amountPt > remainingPt) return t("bill.err.over_remaining");
  if (pay.method !== "cash" && amountPt > 0 && !pay.reference.trim()) return t("bill.err.invalid");
  return "";
}

/**
 * The money step: the form's state, its rules, the one call that takes the payment, and the
 * payment id it produced. It does not decide where the person goes next - the invoice page
 * navigates after paying, the patient's file keeps the receipt where the money was taken.
 */
export function useTakePayment() {
  const qc = useQueryClient();
  const [pay, setPay] = useState<PayState>(emptyPay());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [paidPaymentId, setPaidPaymentId] = useState<number | undefined>();

  const amountPt = pay.amount.trim() ? toPiasters(parseAmountInput(pay.amount) ?? "0") : 0;

  /** Takes the payment on one bill. Returns the bill as the server has it, or undefined. */
  const take = async (invoiceId: number, remainingPt: number): Promise<Invoice | undefined> => {
    const msg = moneyError(pay, remainingPt);
    if (msg) {
      setError(msg);
      return undefined;
    }
    if (amountPt <= 0) return undefined;
    setBusy(true);
    setError("");
    try {
      const invoice = await api.takePayment(invoiceId, {
        method: pay.method,
        amount: fromPiasters(amountPt),
        reference: pay.reference,
        payer_name: pay.payer,
        note: pay.note,
      });
      qc.setQueryData(["invoice", invoiceId], invoice);
      await qc.invalidateQueries();
      setPay(emptyPay());
      // The receipt is fetched by bill and payment: the newest payment is the one just taken.
      setPaidPaymentId(undefined);
      return invoice;
    } catch (e) {
      setError(billError(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setPay(emptyPay());
    setError("");
    setPaidPaymentId(undefined);
  };

  return { pay, setPay, amountPt, busy, error, setError, paidPaymentId, take, reset };
}

/**
 * The receipt as it prints, 80 mm on the roll, shared by the counter and the patient's file so
 * the paper is the same paper wherever the money was taken.
 *
 * A collection receipt prints a payment. No payment, or a payment that collected nothing, means
 * there is no receipt: printing one would show المدفوع 0.00.
 */
export function ReceiptCard({ invoiceId, payments, paymentId, onPick, onBeforePrint, onClose }: {
  invoiceId: number | undefined;
  payments?: PaymentRow[];
  paymentId: number | undefined;
  onPick?: (id: number | undefined) => void;
  onBeforePrint?: (paymentId: number | undefined) => Promise<void> | void;
  onClose?: () => void;
}) {
  const receipt = useReceipt(invoiceId, paymentId);
  const ready = Boolean(receipt.data?.payment) && Number(receipt.data?.payment?.amount ?? 0) > 0;
  // On the invoice page the receipt is one card among several: with no payment to print it is not
  // there at all. In the dialog the money was just taken in place, so the card stays with its
  // reason and the way out instead of leaving an empty frame.
  if (!ready && !onClose) return null;
  return (
    <div className="receipt-wrap">
      <div className="receipt-wrap__head"><Icon name="printer" /><span>{t("bill.receipt")}</span><span className="receipt-wrap__size">80 mm</span></div>
      {ready && payments && payments.length > 1 && onPick && (
        <select aria-label={t("bill.receipt_for")} value={paymentId ?? ""} onChange={(e) => onPick(Number(e.target.value) || undefined)}>
          <option value="">{t("bill.receipt")}</option>
          {payments.map((p) => <option key={p.id} value={p.id}>{p.kind === "refund" ? "−" : ""}{formatEgp(p.amount)} · {t(`bill.method.${p.method}` as MessageKey)}</option>)}
        </select>
      )}
      {ready && receipt.data ? (
        <div className="receipt-scroll scroll-area"><Receipt data={receipt.data} /></div>
      ) : (
        <p className="caption muted" role="status">{receipt.isError ? t("common.generic_error") : t("common.loading")}</p>
      )}
      <div className="row">
        <button className="btn btn--secondary btn--sm" type="button" disabled={!ready} onClick={() => { void onBeforePrint?.(paymentId); printSurface(RECEIPT_ROLL); }}><Icon name="printer" /><span>{t("bill.print")}</span></button>
        {onClose && <button className="btn btn--glass btn--sm" type="button" onClick={onClose}>{t("common.close")}</button>}
      </div>
    </div>
  );
}
