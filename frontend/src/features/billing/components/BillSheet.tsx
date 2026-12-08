import { t, type MessageKey } from "../../../i18n";
import { formatShortDate, shortDate } from "../../../lib/format";
import { formatEgp } from "../money";
import type { BillPaper, InvoiceStatus } from "../types";

const STATUS: Record<InvoiceStatus, MessageKey> = {
  draft: "bill.status.draft",
  issued: "bill.status.issued",
  void: "bill.status.void",
};

/** One bill on one page, printed from the statement.
 *
 *  The figures that belong to the bill are the ones that stood when it was issued: the lines it
 *  was issued with, its discount and its total. The payments are every payment taken against it,
 *  each with its own date and the drawer it landed in. What is left is the figure as of now, so
 *  the paper says "as of now" beside it instead of letting the reader guess which balance it is
 *  (Main, 8 Dec). */
export function BillSheet({ data }: { data: BillPaper }) {
  return (
    <div
      id="bill-print"
      className="print-sheet bill-print"
      role="document"
      aria-label={t("billp.title")}
      data-testid="bill-sheet"
    >
      <header className="print-sheet__head">
        <div>
          <div className="print-sheet__clinic">{data.clinic.name_ar}</div>
          <div className="print-sheet__sub">{data.clinic.branch_ar}</div>
        </div>
        <div className="print-sheet__logo">{t("billp.title")}</div>
      </header>
      {data.is_void && (
        <p className="bill-print__void" data-testid="bill-void">
          {t("billp.void_banner")} · {t("billp.voided")}
        </p>
      )}
      <div className="print-sheet__meta bill-print__meta">
        <span>
          {t("bill.number")} <b className="num ltr">{data.invoice.number}</b>
        </span>
        <span>
          {t("billp.date")}: {shortDate(data.invoice.date)}
        </span>
        <span>
          {t("billp.patient")}: {data.patient.full_name} · <span className="num ltr">{data.patient.file_number}</span>
        </span>
        {data.invoice.doctor && (
          <span>
            {t("bill.doctor")}: {data.invoice.doctor}
          </span>
        )}
        <span>
          {t("billp.status")}: {t(STATUS[data.invoice.status])}
        </span>
      </div>
      <table className="print-sheet__table bill-print__lines">
        <thead>
          <tr>
            <th>{t("bill.proc")}</th>
            <th>{t("bill.tooth")}</th>
            <th>{t("bill.qty")}</th>
            <th>{t("bill.price")}</th>
            <th>{t("bill.discount")}</th>
            <th>{t("bill.line_total")}</th>
          </tr>
        </thead>
        <tbody>
          {data.lines.map((line, i) => (
            <tr key={`${line.name_ar}-${i}`} className={line.is_reversal ? "bill-print__reversal" : undefined}>
              <td>
                {line.name_ar}
                {line.is_reversal && <span className="bill-print__undo"> · {t("bill.reversal")}</span>}
              </td>
              <td className="num ltr">{line.tooth ?? ""}</td>
              <td className="num ltr">{line.quantity}</td>
              <td className="cell-num">{formatEgp(line.unit_price)}</td>
              <td className="cell-num">{formatEgp(line.discount)}</td>
              <td className="cell-num">{formatEgp(line.total)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="bill-print__sums">
        <span>
          {t("bill.gross")}: <b>{formatEgp(data.gross)}</b>
        </span>
        <span>
          {t("billp.line_discount")}: <b>{formatEgp(data.line_discount)}</b>
        </span>
        <span>
          {t("bill.invoice_discount")}: <b>{formatEgp(data.invoice_discount)}</b>
        </span>
        <span className="bill-print__total">
          {t("billp.total")}: <b>{formatEgp(data.total)}</b>
        </span>
        <span>
          {t("billp.paid_so_far")}: <b>{formatEgp(data.paid)}</b>
        </span>
        {/* The only figure on this paper that moves after the bill was issued, and it says so. */}
        <span className="bill-print__now" data-testid="bill-remaining-now">
          {t("billp.remaining_now")}: <b>{formatEgp(data.remaining_now)}</b>
        </span>
        {data.credit !== "0.00" && (
          <span data-testid="bill-credit">
            {t("billp.credit")}: <b>{formatEgp(data.credit)}</b>
          </span>
        )}
      </div>
      {/* The amount note belongs to a bill something came off. A void bill cancelled nothing by
          value, and its banner already says the whole bill is cancelled: printing "أُلغيت أعمال
          ... بقيمة 0.00" under it would state a false amount and contradict the banner. */}
      {data.changed_after_issue && Number(data.cancelled) > 0 && (
        <p className="bill-print__changed" data-testid="bill-changed">
          {t("billp.changed_before")} <b>{formatEgp(data.cancelled)}</b>
          {t("billp.changed_after")}
        </p>
      )}
      <h3 className="bill-print__h">{t("billp.payments")}</h3>
      {data.payments.length === 0 ? (
        <p className="bill-print__none">{t("billp.no_payments")}</p>
      ) : (
        <table className="print-sheet__table bill-print__payments">
          <thead>
            <tr>
              <th>{t("billp.date")}</th>
              <th>{t("bill.method")}</th>
              <th>{t("stmt.shift")}</th>
              <th>{t("billp.amount")}</th>
            </tr>
          </thead>
          <tbody>
            {data.payments.map((pay) => (
              <tr key={pay.payment_id}>
                <td>{pay.date ? shortDate(pay.date) : ""}</td>
                <td>{pay.method}</td>
                <td>
                  {[
                    pay.shift?.cashier ?? "",
                    pay.shift?.counter ?? "",
                    pay.shift ? t(pay.shift.is_open ? "stmt.shift_open" : "stmt.shift_closed") : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </td>
                <td className="cell-num">{formatEgp(pay.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="bill-print__note">{t("billp.note")}</p>
      <div className="print-sheet__foot">
        <span className="print-sheet__sign">{t("print.signature")}</span>
        <span>
          {t("stmt.printed")}: {formatShortDate(new Date())}
        </span>
      </div>
    </div>
  );
}
