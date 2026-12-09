import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Link, useParams } from "react-router-dom";

import { t, type MessageKey } from "../../../i18n";
import { formatShortDate, shortDate } from "../../../lib/format";
import { ApiError } from "../../../lib/http";
import { A4_SHEET, RECEIPT_ROLL, printSurface } from "../../../lib/print";
import { useMe } from "../../auth/hooks";
import { PatientBanner } from "../../patients/components/PatientBanner";
import { usePatient } from "../../patients/hooks";
import type { Patient } from "../../patients/types";
import { BillSheet } from "../components/BillSheet";
import { Receipt } from "../components/Receipt";
import { useBill, usePatientStatement, useReceipt } from "../hooks";
import { formatEgp } from "../money";
import type { PatientStatement, StatementKind, StatementRow } from "../types";

/** What each row is, in the words the desk uses. */
const KIND: Record<StatementKind, MessageKey> = {
  charge: "stmt.kind.charge",
  reversal: "stmt.kind.reversal",
  discount: "stmt.kind.discount",
  adjustment: "stmt.kind.adjustment",
  payment: "stmt.kind.payment",
  refund: "stmt.kind.refund",
  advance: "stmt.kind.advance",
  advance_used: "stmt.kind.advance_used",
  credit_used: "stmt.kind.credit_used",
  credit: "stmt.kind.credit",
};

/** The rows that are a bill's own lines: their invoice number prints that bill. A payment's
 *  reference names the bill too, but a payment has its receipt, not a bill, to print. */
const BILL_KINDS: StatementKind[] = ["charge", "reversal", "discount"];

function RowCells({
  row,
  onReceipt,
  onBill,
}: {
  row: StatementRow;
  onReceipt?: (row: StatementRow) => void;
  onBill?: (invoiceId: number) => void;
}) {
  const kind = t(KIND[row.kind]);
  // A credit's own label already says what it is, so the caption is not repeated under it.
  const caption = [row.label === kind ? "" : kind, row.counts ? "" : t("stmt.memo")]
    .filter(Boolean)
    .join(" · ");
  // Which drawer took the money: the shift, its cashier, the counter when the branch runs one,
  // and whether that drawer is still open. A payment you cannot trace to a drawer is a number
  // with no place behind it (Youssef, 7 Dec).
  const drawer = row.shift
    ? [
        `${t("stmt.shift")} ${row.shift.cashier}`,
        row.shift.counter,
        t(row.shift.is_open ? "stmt.shift_open" : "stmt.shift_closed"),
      ]
        .filter(Boolean)
        .join(" · ")
    : "";
  return (
    <>
      <td>
        <span className="date">{shortDate(row.date)}</span>
      </td>
      <td>
        <span className="stmt__label">{row.label}</span>
        {caption && <span className="stmt__kind">{caption}</span>}
        {row.reference &&
          (onBill && row.invoice_id !== null && BILL_KINDS.includes(row.kind) ? (
            <button
              className="stmt__ref stmt__ref--bill ltr num"
              type="button"
              onClick={() => onBill(row.invoice_id as number)}
              aria-label={`${t("billp.print")} ${row.reference}`}
            >
              {row.reference}
            </button>
          ) : (
            <span className="stmt__ref ltr num">{row.reference}</span>
          ))}
        {drawer && (
          <span className="stmt__drawer" data-testid={row.payment_id ? `stmt-drawer-${row.payment_id}` : undefined}>
            {drawer}
          </span>
        )}
        {onReceipt && row.payment_id !== null && row.invoice_id !== null && (
          <button className="stmt__receipt" type="button" onClick={() => onReceipt(row)}>
            {t("stmt.receipt")}
          </button>
        )}
      </td>
      <td className="cell-num">{formatEgp(row.amount)}</td>
      <td className="cell-num">{formatEgp(row.balance)}</td>
    </>
  );
}

/** The paper version: one patient, his own money, no sidebar (Main, 7 Dec). */
function Sheet({ patient, data }: { patient: Patient; data: PatientStatement }) {
  return (
    <div id="stmt-print" className="print-sheet" role="document" aria-label={t("print.clinic")}>
      <header className="print-sheet__head">
        <div>
          <div className="print-sheet__clinic">{t("print.clinic")}</div>
          <div className="print-sheet__sub">{t("print.clinic_sub")}</div>
        </div>
        <div className="print-sheet__logo">{t("print.clinic_mark")}</div>
      </header>
      <div className="print-sheet__meta stmt-print__meta">
        <span>{patient.full_name}</span>
        <span>
          {t("patients.rx.file")}: {patient.file_number}
        </span>
        <span>
          {t("stmt.printed")}: {formatShortDate(new Date())}
        </span>
      </div>
      <h2 className="print-sheet__title">{t("stmt.title")}</h2>
      <div className="stmt-print__totals">
        <span>
          {t("stmt.charged")}: <b>{formatEgp(data.totals.charged)}</b>
        </span>
        <span>
          {t("stmt.paid")}: <b>{formatEgp(data.totals.paid)}</b>
        </span>
        <span>
          {t("stmt.remaining")}: <b>{formatEgp(data.totals.remaining)}</b>
        </span>
      </div>
      <table className="print-sheet__table stmt-print__table">
        <thead>
          <tr>
            <th>{t("stmt.date")}</th>
            <th>{t("stmt.label")}</th>
            <th>{t("stmt.amount")}</th>
            <th>{t("stmt.balance")}</th>
          </tr>
        </thead>
        <tbody>
          {data.rows.length === 0 && (
            <tr>
              <td colSpan={4}>{t("stmt.empty")}</td>
            </tr>
          )}
          {data.rows.map((row, i) => (
            <tr key={`${row.kind}-${row.reference}-${i}`}>
              <RowCells row={row} />
            </tr>
          ))}
        </tbody>
      </table>
      <p className="stmt-print__note">{t("stmt.note")}</p>
    </div>
  );
}

/** One patient's money, oldest first, with the balance after every row: what he was charged, what
 *  he paid, what is left. The company's share and its settlements are not this screen (Youssef,
 *  7 Dec). */
export function StatementPage() {
  const id = Number(useParams().id);
  const patient = usePatient(id);
  const me = useMe().data;
  const allowed = me?.permissions.includes("invoices.read") ?? false;
  const q = usePatientStatement(id, allowed);
  const [printing, setPrinting] = useState(false);
  // The one payment whose receipt is on screen: a receipt is a single payment, so it is fetched
  // for that payment's own id rather than read off the invoice's latest one.
  const [receiptFor, setReceiptFor] = useState<{ invoice: number; payment: number } | null>(null);
  const receipt = useReceipt(receiptFor?.invoice, receiptFor?.payment);
  // The one bill whose paper is on screen: one page, A4, printed and then taken down again.
  const [billFor, setBillFor] = useState<number | null>(null);
  const bill = useBill(billFor);
  const print = () => {
    setReceiptFor(null);
    setBillFor(null);
    setPrinting(true);
    // The sheet has to be mounted before the print snapshot, and it brings its own paper.
    window.setTimeout(() => printSurface(A4_SHEET), 60);
  };
  const printBill = (invoiceId: number) => {
    setPrinting(false);
    setReceiptFor(null);
    setBillFor(invoiceId);
  };
  // The bill's paper prints once its own data is here, on A4, and comes down when the dialog
  // closes: two sheets mounted at once would print on the same paper.
  useEffect(() => {
    if (billFor === null || !bill.data) return;
    const timer = window.setTimeout(() => printSurface(A4_SHEET), 60);
    const done = () => setBillFor(null);
    window.addEventListener("afterprint", done, { once: true });
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("afterprint", done);
    };
  }, [billFor, bill.data]);
  const printReceipt = (row: StatementRow) => {
    if (row.payment_id === null || row.invoice_id === null) return;
    setPrinting(false);
    setBillFor(null);
    setReceiptFor({ invoice: row.invoice_id, payment: row.payment_id });
  };
  // The receipt prints once its own data is here, on the 80 mm roll: mounted first, then the
  // snapshot, the same way the statement sheet does it.
  useEffect(() => {
    if (!receiptFor || !receipt.data?.payment) return;
    const timer = window.setTimeout(() => printSurface(RECEIPT_ROLL), 60);
    return () => window.clearTimeout(timer);
  }, [receiptFor, receipt.data]);

  if (Number.isNaN(id)) {
    return (
      <p role="alert" className="pt-pad">
        {t("patients.not_found")}
      </p>
    );
  }
  if (patient.isPending) {
    return (
      <div className="page" role="status">
        {t("common.loading")}
      </div>
    );
  }
  if (patient.isError) {
    const missing = patient.error instanceof ApiError && patient.error.status === 404;
    return (
      <div className="pt-pad" role="alert">
        <p>{missing ? t("patients.not_found") : t("patients.error")}</p>
        <Link to="/patients">{t("patients.crumb")}</Link>
      </div>
    );
  }
  const p = patient.data;
  const data = q.data;

  return (
    <>
      <div className="crumb">
        <Link to="/patients">{t("patients.crumb")}</Link>
        <Link to={`/patients/${p.id}`}>{t("patients.file")}</Link>
        <span>{t("stmt.crumb")}</span>
      </div>
      <PatientBanner patient={p} />
      <section className="stmt">
        <div className="stmt__head">
          <div className="stmt__title">{t("stmt.title")}</div>
          <div className="spacer" />
          {allowed && data && (
            <button className="btn btn--secondary btn--sm" type="button" onClick={print}>
              {t("stmt.print")}
            </button>
          )}
        </div>
        {!allowed && (
          <p className="pt-pad" role="status">
            {t("stmt.denied")}
          </p>
        )}
        {allowed && q.isPending && (
          <p className="pt-pad" role="status">
            {t("common.loading")}
          </p>
        )}
        {allowed && q.isError && (
          <p className="pt-pad" role="alert">
            {t("common.generic_error")}
          </p>
        )}
        {allowed && data && (
          <>
            <div className="stmt__totals">
              <div className="stmt__total" data-testid="stmt-charged">
                <span className="stmt__total-label">{t("stmt.charged")}</span>
                <b className="stmt__total-value">{formatEgp(data.totals.charged)}</b>
              </div>
              <div className="stmt__total" data-testid="stmt-paid">
                <span className="stmt__total-label">{t("stmt.paid")}</span>
                <b className="stmt__total-value">{formatEgp(data.totals.paid)}</b>
              </div>
              <div className="stmt__total stmt__total--remaining" data-testid="stmt-remaining">
                <span className="stmt__total-label">{t("stmt.remaining")}</span>
                <b className="stmt__total-value">{formatEgp(data.totals.remaining)}</b>
              </div>
            </div>
            <p className="stmt__note">{t("stmt.note")}</p>
            <div className="card">
              <table className="lines stmt__table">
                <thead>
                  <tr>
                    <th>{t("stmt.date")}</th>
                    <th>{t("stmt.label")}</th>
                    <th className="cell-num">{t("stmt.amount")}</th>
                    <th className="cell-num">{t("stmt.balance")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.length === 0 && (
                    <tr>
                      <td colSpan={4} className="muted">
                        {t("stmt.empty")}
                      </td>
                    </tr>
                  )}
                  {data.rows.map((row, i) => (
                    <tr key={`${row.kind}-${row.reference}-${i}`}>
                      <RowCells row={row} onReceipt={printReceipt} onBill={printBill} />
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
      {printing && data && createPortal(<Sheet patient={p} data={data} />, document.body)}
      {billFor !== null && bill.data && createPortal(<BillSheet data={bill.data} />, document.body)}
      {receiptFor && receipt.data?.payment && createPortal(
        <div className="receipt-print">
          <Receipt data={receipt.data} />
        </div>,
        document.body,
      )}
    </>
  );
}
