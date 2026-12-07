import { t, type MessageKey } from "../../../i18n";
import { clockFromIso } from "../../../lib/clock";
import logoUrl from "../../../img/logo.jpg";
import { code128Bars } from "../barcode";
import { formatEgp } from "../money";
import type { Receipt as ReceiptData } from "../types";

const dateFmt = new Intl.DateTimeFormat("ar-EG-u-nu-latn-ca-gregory", {
  day: "numeric", month: "long", year: "numeric", timeZone: "Africa/Cairo",
});

/** One module is 0.25 mm: 5 dots at 203 dpi, so no bar is ever rounded to a different width. */
export const MODULE_MM = 0.25;

export function Barcode({ text }: { text: string }) {
  const { bars, width } = code128Bars(text);
  return (
    <svg className="receipt__barcode" viewBox={`0 0 ${width} 40`} width={`${width * MODULE_MM}mm`} height="12mm" shapeRendering="crispEdges" role="img" aria-label={text} data-testid="barcode">
      {bars.map(([x, w]) => <rect key={x} x={x} y={0} width={w} height={40} fill="#000" />)}
    </svg>
  );
}

/** The 80 mm thermal receipt. Black on white, no colour carries meaning, server numbers only. */
export function Receipt({ data }: { data: ReceiptData }) {
  const p = data.payment;
  return (
    <div className="receipt" id="receipt" data-testid="receipt">
      <div className="receipt__brand">
        <img className="receipt__logo" src={logoUrl} width={30} height={30} alt="" />
        <div className="receipt__brand-name">{data.clinic.name_ar}</div>
        <div className="receipt__brand-sub">{data.clinic.branch_ar}</div>
      </div>
      <hr />
      <div className="receipt__title">{data.title}</div>
      <div className="receipt__meta">
        <div><span className="k">{t("bill.number")}</span><span className="v num ltr">{data.number ?? ""}</span></div>
        <div>
          <span className="k">التاريخ</span>
          {/* The Arabic date and the Latin clock are two runs in one line: each is isolated, or the
              clock's meridiem jumps to the wrong end and the date reads scrambled on the paper. */}
          <span className="v" data-testid="receipt-date">
            <bdi>{dateFmt.format(new Date(data.printed_for))}</bdi>
            {" · "}
            <bdi className="num" dir="ltr">{clockFromIso(data.printed_for)}</bdi>
          </span>
        </div>
        <div><span className="k">المريض</span><span className="v">{data.patient.full_name} · <span className="num ltr">{data.patient.file_number}</span></span></div>
        {data.payer && (
          <>
            <div><span className="k">{t("bill.payer_company")}</span><span className="v">{data.payer.company}</span></div>
            <div><span className="k">{t("bill.payer_card")}</span><span className="v num ltr">{data.payer.medical_card_number}</span></div>
          </>
        )}
      </div>
      {/* The drawer the money went into, as it stands now: a payment taken in a drawer that has
          since closed says so, and its window is printed as it was (Main, 7 Dec). */}
      {data.drawer && (
        <div className="receipt__meta receipt__drawer" data-testid="receipt-drawer">
          <div>
            <span className="k">{t("receipt.drawer")}</span>
            <span className="v">
              {data.drawer.cashier}
              {data.drawer.counter ? ` · ${data.drawer.counter}` : ""}
            </span>
          </div>
          <div>
            <span className="k">{t("receipt.shift")}</span>
            <span className="v" data-testid="receipt-shift-window">
              <bdi className="date">{dateFmt.format(new Date(data.drawer.opened_at))}</bdi>
              {" · "}
              <bdi className="num" dir="ltr">{clockFromIso(data.drawer.opened_at)}</bdi>
              {data.drawer.closed_at ? (
                <>
                  {" - "}
                  <bdi className="num" dir="ltr">{clockFromIso(data.drawer.closed_at)}</bdi>
                  {" · "}
                  {t("receipt.shift_closed")}
                </>
              ) : (
                <> · {t("receipt.shift_open")}</>
              )}
            </span>
          </div>
        </div>
      )}
      <hr />
      <div>
        {data.lines.map((l, i) => (
          <div className="receipt__line" key={i}>
            <span className="receipt__line-name">
              <b>{l.name_ar}</b>
              {l.quantity > 1 && <span className="muted"> × <span className="num">{l.quantity}</span></span>}
              {l.tooth && <span className="muted"> ({l.tooth})</span>}
              {l.is_reversal && <span className="muted"> · {t("bill.reversal")}</span>}
            </span>
            <span className="receipt__line-amt">{l.is_reversal ? `-${formatEgp(l.total)}` : formatEgp(l.total)}</span>
          </div>
        ))}
      </div>
      <hr />
      <div className="receipt__sum">
        <div><span>{t("bill.gross")}</span><span className="v">{formatEgp(data.gross)}</span></div>
        <div><span>{t("bill.discount")}</span><span className="v">{formatEgp(data.discount)}</span></div>
        <div><span>{t("bill.due")}</span><span className="v">{formatEgp(data.total)}</span></div>
        {p && (
          <div className="strong">
            <span>{p.kind === "refund" ? "المسترد" : "المدفوع الآن"} ({t(`bill.method.${p.method}` as MessageKey)})</span>
            <span className="v">{formatEgp(p.amount)}</span>
          </div>
        )}
        {/* The bill's running total, named for what it is: the payments taken on this bill up to
            now, which on a second payment includes money taken after this receipt's. The only
            figure on this paper that says "after this payment" is the one below it. */}
        {(!p || Number(data.paid) !== Number(p.amount)) && (
          <div data-testid="receipt-paid"><span>{t("receipt.paid_so_far")}</span><span className="v">{formatEgp(data.paid)}</span></div>
        )}
        {Number(data.credit) > 0 && <div><span>{t("bill.credit")}</span><span className="v">{formatEgp(data.credit)}</span></div>}
        {/* Two different figures, and each says which one it is: what is left on this bill as of
            now, and what the patient still owed at the moment this payment was taken. A receipt
            that printed only "المتبقي" left the reader to guess (Main, 7 Dec). */}
        <div>
          <span>{t("receipt.remaining_bill")}</span>
          <span className="v">{formatEgp(data.remaining)}</span>
        </div>
        {data.remaining_after !== null && (
          <div className="strong" data-testid="receipt-remaining-after">
            <span>{t("receipt.remaining_after")}</span>
            <span className="v">{formatEgp(data.remaining_after)}</span>
          </div>
        )}
      </div>
      {p?.voucher && (
        <div className="receipt__voucher" data-testid="voucher-sign">
          <div className="receipt__voucher-line"><span>{t("bill.refund_approved_by")}</span><span className="v">{p.approved_by}</span></div>
          {p.approved_at && (
            <div className="receipt__voucher-line">
              <span>{t("bill.refund_approved_on")}</span>
              <span className="v"><bdi className="date">{dateFmt.format(new Date(p.approved_at))}</bdi></span>
            </div>
          )}
          <div className="receipt__sign">
            <span>{t("bill.refund_signature")}</span>
            <span className="receipt__sign-line" aria-hidden="true" />
          </div>
        </div>
      )}
      <hr />
      <div className="receipt__foot">
        {p?.payer_name && <>دفعها: {p.payer_name}<br /></>}
        {p?.cashier && <>الاستقبال: {p.cashier}<br /></>}
        {p?.reference && <>رقم العملية: <span className="num ltr">{p.reference}</span><br /></>}
        {p?.late_collection && <>{t("bill.late_collection")}<br /></>}
        شكراً لزيارتكم
      </div>
      <Barcode text={data.barcode} />
      <div className="receipt__code">{data.barcode}</div>
    </div>
  );
}
