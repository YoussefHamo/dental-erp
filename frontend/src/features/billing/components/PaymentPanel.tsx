import { Icon } from "../../../design-system/Icon";
import { t, type MessageKey } from "../../../i18n";
import { dmyToIso, maskDmy } from "../../patients/validation";
import { fromPiasters, parseAmountInput, toPiasters } from "../money";
import { METHODS, type Method } from "../types";

export interface PartDraft { due: string; amount: string }
export interface PayState {
  method: Method; amount: string; payer: string; reference: string; note: string; partsOn: boolean; parts: PartDraft[];
}
export const emptyPay = (payer = ""): PayState => ({ method: "cash", amount: "", payer, reference: "", note: "", partsOn: false, parts: [] });

const MARK: Record<Method, string | null> = { cash: null, card: "VISA", vodafone_cash: "VF", instapay: "IP", orange_cash: "OC" };

/** What would be left after this payment, in piasters, or null when the amount is not valid. */
export function remainingAfter(remainingPt: number, p: PayState): number | null {
  if (p.amount.trim() === "") return remainingPt;
  const a = parseAmountInput(p.amount);
  return a === null ? null : remainingPt - toPiasters(a);
}

export function PaymentPanel({ value, onChange, remainingPt, children }: {
  value: PayState; onChange: (v: PayState) => void; remainingPt: number; children?: React.ReactNode;
}) {
  const set = (patch: Partial<PayState>) => onChange({ ...value, ...patch });
  const left = remainingAfter(remainingPt, value);
  const setPart = (i: number, patch: Partial<PartDraft>) => set({ parts: value.parts.map((p, j) => (j === i ? { ...p, ...patch } : p)) });
  const partsSum = value.parts.reduce((s, p) => s + toPiasters(parseAmountInput(p.amount) ?? "0"), 0);
  return (
    <div className="card pay">
      <div className="pay__head">
        <div className="card__title"><Icon name="wallet" /> {t("bill.pay")}</div>
      </div>
      <div className="pay__body">
        <div className="pay__col">
          <div className="pay__label">{t("bill.method")}</div>
          <div className="methods" role="radiogroup" aria-label={t("bill.method")}>
            {METHODS.map((m) => (
              <button key={m} className="method" type="button" role="radio" aria-checked={value.method === m} onClick={() => set({ method: m })}>
                <span className="method__mark">{MARK[m] ?? <Icon name="cash" className="u-12" />}</span>
                <span className="method__name">{t(`bill.method.${m}` as MessageKey)}</span>
              </button>
            ))}
          </div>
          <div className="pay__row">
            <div className="field">
              <label className="field__label" htmlFor="pay-amount">{t("bill.amount_now")}</label>
              <div className="input-group">
                <input className="input input--num" id="pay-amount" type="text" inputMode="decimal" value={value.amount}
                  onChange={(e) => set({ amount: e.target.value })} aria-invalid={left === null} />
                <span className="input-group__suffix">{t("money.egp")}</span>
              </div>
              {left === null && <span className="field__error" role="alert">{t("bill.bad_amount")}</span>}
              {left !== null && left < 0 && <span className="field__error" role="alert">{t("bill.err.overpayment")}</span>}
            </div>
            <div className="field">
              <label className="field__label" htmlFor="pay-payer">{t("bill.payer")}</label>
              <input className="input" id="pay-payer" type="text" value={value.payer} onChange={(e) => set({ payer: e.target.value })} />
            </div>
          </div>
          {value.method !== "cash" && (
            <div className="field">
              <label className="field__label" htmlFor="pay-ref">{t("bill.reference")}<span className="req" aria-hidden="true">*</span></label>
              <input className="input input--num" id="pay-ref" type="text" value={value.reference} onChange={(e) => set({ reference: e.target.value })} />
            </div>
          )}
          <button className="parts-toggle" type="button" aria-pressed={value.partsOn}
            onClick={() => set({ partsOn: !value.partsOn, parts: !value.partsOn && value.parts.length === 0 ? [{ due: "", amount: left !== null && left > 0 ? fromPiasters(left) : "" }] : value.parts })}>
            <Icon name="wallet" /><span>{t("bill.parts")}</span><span className="switch" />
          </button>
        </div>
        <div className="pay__col">
          {children}
          <div className="field">
            <label className="field__label" htmlFor="pay-note">{t("bill.note")}</label>
            <input className="input" id="pay-note" type="text" value={value.note} onChange={(e) => set({ note: e.target.value })} />
          </div>
          {value.partsOn && (
            <div className="field" id="partsFields">
              <span className="field__label">{t("bill.follow_up")}</span>
              {value.parts.map((p, i) => (
                <div className="pay__row" key={i}>
                  <input className="input input--num" aria-label={`${t("bill.part_due")} ${i + 1}`} placeholder="dd/mm/yyyy" value={p.due}
                    onChange={(e) => setPart(i, { due: maskDmy(e.target.value) })} aria-invalid={p.due.length === 10 && !dmyToIso(p.due)} />
                  <input className="input input--num" aria-label={`${t("bill.part_amount")} ${i + 1}`} value={p.amount} onChange={(e) => setPart(i, { amount: e.target.value })} />
                </div>
              ))}
              <button className="btn btn--secondary btn--sm" type="button" onClick={() => set({ parts: [...value.parts, { due: "", amount: "" }] })}>{t("bill.add_part")}</button>
              {left !== null && partsSum !== left && <span className="field__error" role="alert">{t("bill.parts_sum")}</span>}
              <span className="caption muted">{t("bill.parts_note")}</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
