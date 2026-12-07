import { shortDate } from "../../../lib/format";
import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t, type MessageKey } from "../../../i18n";
import { billStateKey } from "../billState";
import { cairoToday } from "../../appointments/time";
import { useSchedule } from "../../appointments/hooks";
import { Dialog } from "../../appointments/components/Dialog";
import { PatientPicker } from "../../appointments/components/PatientPicker";
import { useMe } from "../../auth/hooks";
import { printSurface, RECEIPT_ROLL } from "../../../lib/print";
import type { PatientRow } from "../../patients/types";
import { dmyToIso, formatPhone } from "../../patients/validation";
import { useBranch } from "../../shell/branchContext";
import { Balance } from "../components/Balance";
import { emptyPay, PaymentPanel, remainingAfter, type PayState } from "../components/PaymentPanel";
import { Receipt } from "../components/Receipt";
import { billError } from "../errors";
import { billingApi as api, useCatalogue, useCurrentShift, useInvoice, useReceipt, useRefundActions } from "../hooks";
import { formatEgp, fromPiasters, parseAmountInput, toPiasters } from "../money";
import type { Invoice, InvoiceBody, LineDraft } from "../types";

let keySeq = 1;

/** Preview only: the server recomputes every total when the draft is saved. */
export function previewTotals(lines: LineDraft[], invoiceDiscount: string) {
  let gross = 0, disc = 0;
  for (const l of lines) {
    const g = toPiasters(l.unit_price ?? "0") * l.quantity;
    gross += g;
    disc += Math.min(g, toPiasters(parseAmountInput(l.discount) ?? "0"));
  }
  const inv = toPiasters(parseAmountInput(invoiceDiscount) ?? "0");
  const total = Math.max(0, gross - disc - inv);
  return { gross, discount: disc + inv, total };
}

export function InvoicePage() {
  const { id } = useParams();
  const invoiceId = id ? Number(id) : undefined;
  const { current } = useBranch();
  const me = useMe().data;
  const perms = me?.permissions ?? [];
  const navigate = useNavigate();
  const notice = (useLocation().state as { notice?: string } | null)?.notice ?? "";
  const qc = useQueryClient();
  const existing = useInvoice(invoiceId);
  const inv = existing.data;
  const branchId = inv?.branch.id ?? current?.id;
  const shift = useCurrentShift(branchId);
  const schedule = useSchedule(branchId, cairoToday());

  const [patient, setPatient] = useState<PatientRow | null>(null);
  const [doctor, setDoctor] = useState<number | undefined>();
  const [lines, setLines] = useState<LineDraft[]>([]);
  const [invDiscount, setInvDiscount] = useState("");
  const [discReason, setDiscReason] = useState("");
  const [pay, setPay] = useState<PayState>(emptyPay());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [receiptPayment, setReceiptPayment] = useState<number | undefined>();
  const [reasonFor, setReasonFor] = useState<null | { kind: "void" } | { kind: "refund"; paymentId: number; max: string }>(null);
  const [reasonText, setReasonText] = useState("");
  const [refundAmount, setRefundAmount] = useState("");
  const refunds = useRefundActions();

  // The doctor a bill is collected on is the bill's own fact, not a question asked again at the
  // counter: an issued bill already carries it, and there is no field left to answer it in, so
  // asking made paying a second instalment impossible ("اختار الطبيب" with nowhere to choose).
  const billDoctor = inv?.doctor?.id ?? doctor;
  const draft = !inv || inv.status === "draft";
  const catalogue = useCatalogue(branchId, billDoctor, inv ? inv.patient.id : patient?.id);
  const receipt = useReceipt(inv && inv.status !== "draft" ? inv.id : undefined, receiptPayment);

  const [hydrated, setHydrated] = useState<number | null>(null);
  if (inv && inv.status === "draft" && hydrated !== inv.id) {
    setHydrated(inv.id);
    setDoctor(inv.doctor.id);
    setLines(inv.lines.map((l) => ({ key: keySeq++, procedure: l.procedure, name_ar: l.name_ar, unit_price: l.unit_price, quantity: l.quantity, tooth: l.tooth, discount: l.discount, discount_reason: l.discount_reason })));
    setInvDiscount(inv.invoice_discount === "0.00" ? "" : inv.invoice_discount);
    setDiscReason(inv.discount_reason);
  }

  const canDiscount = perms.includes("invoices.discount");
  const totals = useMemo(() => previewTotals(lines, invDiscount), [lines, invDiscount]);
  const server = inv && inv.status !== "draft" ? inv : null;
  const showTotal = server ? toPiasters(server.total) : totals.total;
  const showPaid = server ? toPiasters(server.paid) : 0;
  // A credit the clinic holds for the patient settles the rest: the invoice never owes less
  // than nothing, and the credit is its own row, never a negative المتبقي.
  const remainingPt = Math.max(0, showTotal - showPaid);
  const creditPt = server?.credit ? toPiasters(server.credit) : 0;
  const amountPt = pay.amount.trim() ? toPiasters(parseAmountInput(pay.amount) ?? "0") : 0;
  const open = shift.data;

  const addLine = (itemId: number) => {
    const it = catalogue.data?.find((c) => c.id === itemId);
    if (!it || it.unit_price === null) return;
    setLines((ls) => [...ls, { key: keySeq++, procedure: it.id, name_ar: it.name_ar, unit_price: it.unit_price, quantity: 1, tooth: "", discount: "", discount_reason: "" }]);
  };
  const patchLine = (key: number, patch: Partial<LineDraft>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const body = (): InvoiceBody => ({
    doctor: billDoctor as number,
    lines: lines.map((l) => ({ procedure: l.procedure, quantity: l.quantity, tooth: l.tooth, discount: parseAmountInput(l.discount) ?? "0.00", discount_reason: l.discount_reason })),
    invoice_discount: parseAmountInput(invDiscount) ?? "0.00", discount_reason: discReason, notes: pay.note,
  });

  const validate = (): string => {
    if (!inv && !patient) return t("bill.need_patient");
    if (inv && !billDoctor) return t("bill.no_doctor");
    if (!billDoctor) return t("bill.need_doctor");
    // The lines check is a draft's check: an issued bill keeps its lines on the server, so its
    // own draft state is empty here and asking it for lines refused every later payment.
    if (draft && lines.length === 0) return t("bill.need_lines");
    if (pay.amount.trim() && parseAmountInput(pay.amount) === null) return t("bill.bad_amount");
    if (amountPt > remainingPt) return t("bill.err.over_remaining");
    if (pay.method !== "cash" && amountPt > 0 && !pay.reference.trim()) return t("bill.err.invalid");
    return "";
  };

  const saveDraft = async (): Promise<Invoice> => {
    const b = body();
    return inv ? api.updateInvoice(inv.id, b) : api.createInvoice({ ...b, patient: (patient as PatientRow).id });
  };

  const onDraft = async () => {
    const msg = validate();
    if (msg) return setError(msg);
    setBusy(true); setError("");
    try { const saved = await saveDraft(); await qc.invalidateQueries({ queryKey: ["invoices"] }); navigate(`/invoices/${saved.id}`); }
    catch (e) { setError(billError(e)); } finally { setBusy(false); }
  };

  const collect = async () => {
    const msg = validate();
    if (msg) return setError(msg);
    setBusy(true); setError("");
    let current: Invoice | undefined = inv;
    const seed = (i: Invoice) => { current = i; qc.setQueryData(["invoice", i.id], i); };
    try {
      if (!current || current.status === "draft") {
        seed(await saveDraft());
        seed(await api.issueInvoice((current as Invoice).id));
      }
      if (amountPt > 0) seed(await api.takePayment((current as Invoice).id, { method: pay.method, amount: fromPiasters(amountPt), reference: pay.reference, payer_name: pay.payer, note: pay.note }));
      if (pay.partsOn && pay.parts.length) seed(await api.setPlan((current as Invoice).id, pay.parts.map((p) => ({ due_date: dmyToIso(p.due) ?? "", amount: parseAmountInput(p.amount) ?? "0.00" }))));
      await qc.invalidateQueries();
      setPay(emptyPay());
      navigate(`/invoices/${(current as Invoice).id}`, { replace: true });
    } catch (e) {
      const msg = billError(e);
      await qc.invalidateQueries();
      const made = current as Invoice | undefined;
      if (made && !inv) {
        // The invoice exists (draft or issued, maybe part-paid): land on it with the reason, so a retry can never create a second one.
        navigate(`/invoices/${made.id}`, { replace: true, state: { notice: made.status === "issued" ? t("bill.issued_not_paid") + msg : msg } });
      } else setError(msg);
    } finally { setBusy(false); }
  };

  const discard = async () => {
    if (!inv || !window.confirm(t("bill.delete_confirm"))) return;
    try { await api.deleteDraft(inv.id); await qc.invalidateQueries(); navigate("/invoices", { replace: true }); } catch (e) { setError(billError(e)); }
  };

  const submitReason = async () => {
    if (!inv || !reasonFor) return;
    if (reasonText.trim().length < 3) return setError(t("bill.reason_needed"));
    try {
      if (reasonFor.kind === "void") await api.voidInvoice(inv.id, reasonText.trim());
      else {
        const amt = parseAmountInput(refundAmount);
        if (!amt) return setError(t("bill.bad_amount"));
        if (toPiasters(amt) > toPiasters(reasonFor.max)) return setError(t("bill.refund_over"));
        // An ask, not a payout: the reviewer answers before any money moves (rule 39).
        await refunds.ask.mutateAsync({ payment: reasonFor.paymentId, amount: amt, reason: reasonText.trim() });
      }
      setReasonFor(null); setReasonText(""); setRefundAmount(""); setError("");
      await qc.invalidateQueries();
    } catch (e) { setError(billError(e)); }
  };

  if (invoiceId && existing.isPending) return <main className="page" aria-busy="true" />;
  const doctors = schedule.data?.doctors ?? [];
  const companyName = inv ? (inv.company?.name ?? null) : (patient?.company_name ?? null);
  const pName = inv?.patient.full_name ?? patient?.full_name;
  const pFile = inv?.patient.file_number ?? patient?.file_number;
  const pId = inv?.patient.id ?? patient?.id;
  const canPay = perms.includes("payments.take");
  const canAskRefund = perms.includes("payments.refund_request");
  const canPayRefund = perms.includes("payments.refund_execute");
  const openShift = Boolean(shift.data);
  // From what is still owed, never from the status field alone (Main, 7 Dec).
  const stateKey = inv ? billStateKey(inv) : "bill.status.draft";

  return (
    <main className="page">
      <div className="crumb"><Link to="/invoices">{t("bill.list")}</Link><Icon name="chevron" /><span>{inv ? (inv.number ?? t("bill.no_number")) : t("bill.title")}</span></div>

      {notice && <p className="lock-note" role="alert">{notice}</p>}
      {!open && !shift.isPending && <p className="lock-note" role="alert"><Icon name="lock" /><span>{t("bill.shift_needed")} <Link to="/shift">{t("bill.nav_shift")}</Link></span></p>}

      <section className="inv-banner">
        <div className="inv-banner__patient">
          <span className="avatar">{(pName ?? "؟").slice(0, 2)}</span>
          <div>
            {inv || patient ? (
              <>
                <div className="inv-banner__name">{pName}</div>
                <div className="inv-banner__meta">
                  <span className="ltr">{pFile}</span>
                  {companyName && <><span className="wl-meta__dot" /><span data-testid="inv-company">{companyName}</span></>}
                  {inv?.company && inv.medical_card_number && (
                    <><span className="wl-meta__dot" /><span className="num ltr" data-testid="inv-card">{inv.medical_card_number}</span></>
                  )}
                  {patient && <><span className="wl-meta__dot" /><span className="num ltr">{formatPhone(patient.phone)}</span></>}
                </div>
              </>
            ) : current && <PatientPicker branchId={current.id} value={patient} onChange={setPatient} />}
          </div>
        </div>
        <div className="inv-banner__facts">
          {inv && <div className="inv-fact"><span className="inv-fact__k">{t("bill.number")}</span><span className="inv-fact__v ltr">{inv.number ?? t("bill.no_number")}</span></div>}
          <div className="inv-fact">
            <span className="inv-fact__k"><label htmlFor={draft ? "inv-doctor" : undefined}>{t("bill.doctor")}</label></span>
            {draft ? (
              <select id="inv-doctor" className="select" value={doctor ?? ""} onChange={(e) => { setDoctor(Number(e.target.value) || undefined); setLines([]); }}>
                <option value="">—</option>
                {doctors.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
              </select>
            ) : <span className="inv-fact__v">{inv?.doctor?.full_name ?? t("bill.doctor_missing_short")}</span>}
          </div>
          {pId !== undefined && (
            /* The patient-wide figure is not the bill in front of you, and on a phone the two sit
               close enough to be typed into the wrong box, so it says what it counts and stays
               secondary (hosting, 7 Dec). */
            <div className="inv-fact inv-fact--patient-balance">
              <span className="inv-fact__k">{t("bill.patient_balance")}</span>
              <span className="inv-fact__v"><Balance patientId={pId} /></span>
            </div>
          )}
        </div>
        <div className="spacer" />
        <span className="pill pill--neutral"><span className="pill__dot" />{t(stateKey)}</span>
        {inv?.status === "issued" && perms.includes("invoices.void") && <button className="btn btn--secondary btn--sm" type="button" onClick={() => { setError(""); setReasonFor({ kind: "void" }); }}>{t("bill.void")}</button>}
        {inv?.status === "draft" && <button className="btn btn--secondary btn--sm" type="button" onClick={discard}>{t("bill.delete_draft")}</button>}
      </section>

      <div className="inv">
        <div className="inv-main">
          <div className="card">
            <div className="card__head">
              <div className="card__title"><Icon name="receipt" /> {t("bill.lines")}</div>
              <div className="spacer" />
              <span className="caption muted">{t("bill.preview")}</span>
            </div>
            <table className="lines">
              <thead><tr>
                <th className="lines__idx">#</th><th>{t("bill.proc")}</th><th>{t("bill.tooth")}</th><th className="cell-num">{t("bill.qty")}</th>
                <th className="cell-num lines__price">{t("bill.price")}</th><th className="cell-num lines__disc">{t("bill.discount")}</th><th className="cell-num lines__gross">{t("bill.line_before_discount")}</th><th className="cell-num">{t("bill.line_net")}</th><th />
              </tr></thead>
              <tbody>
                {(draft ? lines : (inv?.lines ?? []).map((l) => ({ key: l.id, procedure: l.procedure, name_ar: l.name_ar, unit_price: l.unit_price, quantity: l.quantity, tooth: l.tooth, discount: l.discount, discount_reason: l.discount_reason, is_reversal: l.is_reversal, total: l.total } as LineDraft))).map((l, i) => {
                  const gross = toPiasters(l.unit_price ?? "0") * l.quantity;
                  const dpt = toPiasters(parseAmountInput(l.discount) ?? "0");
                  // A saved line shows the server's own numbers, never arithmetic done here: a
                  // reversal's discount lives on its charge, so unit x qty - discount would
                  // over-reverse it. A draft previews with the same two numbers the server will
                  // send, so a line never changes value when it is issued.
                  const before = l.total !== undefined ? toPiasters(l.total) : gross;
                  const net = l.net !== undefined ? toPiasters(l.net) : Math.max(0, gross - dpt);
                  return (
                    <tr key={l.key} className={l.is_reversal ? "lines__row--reversal" : undefined}>
                      <td className="lines__idx num">{i + 1}</td>
                      <td><div className="lines__proc">{l.name_ar}{l.is_reversal && <span className="muted"> · {t("bill.reversal")}</span>}</div></td>
                      <td>{draft ? <input className="input" aria-label={t("bill.tooth")} size={3} value={l.tooth} onChange={(e) => patchLine(l.key, { tooth: e.target.value })} /> : (l.tooth ? <span className="tooth">{l.tooth}</span> : <span className="muted">—</span>)}</td>
                      <td className="cell-num">{draft ? <input className="input input--num" aria-label={t("bill.qty")} size={2} value={l.quantity} onChange={(e) => patchLine(l.key, { quantity: Math.max(1, Math.min(99, Number(e.target.value) || 1)) })} /> : l.quantity}</td>
                      <td className="cell-num lines__price">{formatEgp(l.unit_price ?? "0")}</td>
                      <td className="cell-num lines__disc">{draft && canDiscount ? <input className="input input--num" aria-label={t("bill.discount")} size={6} value={l.discount} onChange={(e) => patchLine(l.key, { discount: e.target.value })} /> : formatEgp(parseAmountInput(l.discount) ?? "0.00")}</td>
                      <td className="cell-num lines__gross">{formatEgp(fromPiasters(l.is_reversal ? -before : before))}</td>
                      <td className="cell-num">{formatEgp(fromPiasters(l.is_reversal ? -net : net))}</td>
                      <td className="cell-end">{draft && <button className="icon-btn icon-btn--sm lines__del" type="button" aria-label={t("bill.remove_line")} onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}><Icon name="x" /></button>}</td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot><tr><td colSpan={7}>{t("bill.gross")} (EGP)</td><td className="cell-num bold">{formatEgp(fromPiasters(server ? toPiasters(server.gross) : totals.gross))}</td><td /></tr></tfoot>
            </table>
            {draft && (
              <div className="add-line">
                <Icon name="plus" />
                <select aria-label={t("bill.add_line")} value="" disabled={!doctor} onChange={(e) => addLine(Number(e.target.value))}>
                  <option value="">{t("bill.add_line")}</option>
                  {(catalogue.data ?? []).map((c) => <option key={c.id} value={c.id} disabled={c.unit_price === null}>{c.name_ar}{c.unit_price === null ? ` (${t("bill.no_price")})` : ` · ${formatEgp(c.unit_price)}`}</option>)}
                </select>
              </div>
            )}
          </div>

          {canPay && inv?.status !== "void" && (inv?.status === "issued" && remainingPt <= 0 ? (
            <div className="card pay">
              <div className="pay__head"><div className="card__title"><Icon name="check" /> {t("bill.settled")}</div></div>
              {/* Nothing to say means no body: an empty strip under the title reads as a broken card. */}
              {creditPt > 0 && (
                <div className="pay__body">
                  <p className="lock-note"><Icon name="wallet" /><span>{`${t("bill.settled_credit")} ${formatEgp(fromPiasters(creditPt))}`}</span></p>
                </div>
              )}
            </div>
          ) : (
            <PaymentPanel value={pay} onChange={setPay} remainingPt={remainingPt}>
              {inv && !billDoctor && <p className="lock-note" role="alert"><Icon name="alert" /><span>{t("bill.no_doctor")}</span></p>}
              <div className="pay__label"><Icon name="lock" className="u-11" /> {t("bill.invoice_discount")}</div>
              <div className="input-group">
                <input className="input input--num" type="text" aria-label={t("bill.invoice_discount")} value={invDiscount} disabled={!canDiscount || !draft} onChange={(e) => setInvDiscount(e.target.value)} />
                <span className="input-group__suffix">EGP</span>
              </div>
              {canDiscount && draft && <input className="input" aria-label={t("bill.discount_reason")} placeholder={t("bill.discount_reason")} value={discReason} onChange={(e) => setDiscReason(e.target.value)} />}
              {!canDiscount && <p className="lock-note"><Icon name="lock" /><span>{t("bill.discount_locked")}</span></p>}
            </PaymentPanel>
          ))}
          {server && server.payments.length > 0 && (canAskRefund || canPayRefund || server.refund_requests.length > 0) && (
            <div className="card">
              <div className="card__head">
                <div className="card__title"><Icon name="wallet" /> {t("bill.refunds")}</div>
                <div className="spacer" />
                <span className="caption muted">{t("bill.refunds_hint")}</span>
              </div>
              <table className="lines"><tbody>{server.payments.filter((p) => p.kind === "payment").map((p) => {
                const back = server.payments.filter((r) => r.refund_of === p.id).reduce((a, r) => a + toPiasters(r.amount), 0);
                const left = toPiasters(p.amount) - back;
                const open = server.refund_requests.find((r) => r.payment.id === p.id && (r.status === "requested" || r.status === "approved"));
                return (
                  <tr key={p.id}>
                    <td>{t(`bill.method.${p.method}` as MessageKey)}</td>
                    <td className="cell-num">{formatEgp(p.amount)}</td>
                    <td>{p.late_collection ? t("bill.late_collection") : ""}</td>
                    <td className="cell-end">
                      {/* The state sits on its own line above the button: beside it, it wraps and
                          reads tight at 1280 (Main, 6 Dec). */}
                      <div className="refund-cell">
                      {open ? (
                        <span className={open.status === "approved" ? "pill pill--warn" : "pill pill--neutral"}>
                          <span className="pill__dot" />
                          {open.status === "approved" ? t("bill.refund_approved") : t("bill.refund_waiting")} · {formatEgp(open.amount)}
                        </span>
                      ) : (
                        left > 0 && canAskRefund && (
                          <button className="btn btn--secondary btn--sm" type="button" onClick={() => { setError(""); setRefundAmount(fromPiasters(left)); setReasonFor({ kind: "refund", paymentId: p.id, max: fromPiasters(left) }); }}>{t("bill.refund")}</button>
                        )
                      )}
                      {open?.status === "approved" && canPayRefund && (
                        <button className="btn btn--glass btn--sm" type="button" disabled={!openShift || refunds.pay.isPending}
                          onClick={async () => {
                            setError("");
                            try {
                              const done = await refunds.pay.mutateAsync(open.id);
                              if (done.paid_payment) setReceiptPayment(done.paid_payment);
                            } catch (e) { setError(billError(e)); }
                          }}>{t("bill.refund_pay")}</button>
                      )}
                      </div>
                    </td>
                  </tr>
                );
              })}</tbody></table>
              {server.refund_requests.some((r) => r.status === "rejected" || r.status === "canceled") && (
                <p className="caption muted">{server.refund_requests
                  .filter((r) => r.status === "rejected" || r.status === "canceled")
                  .map((r) => `${formatEgp(r.amount)} · ${r.status === "rejected" ? t("bill.refund_rejected") : t("bill.refund_canceled")}${r.decision_note || r.cancel_note ? ` — ${r.decision_note || r.cancel_note}` : ""}`)
                  .join(" · ")}</p>
              )}
            </div>
          )}
          {server && server.installments && (
            <div className="card"><div className="card__head"><div className="card__title">{t("bill.follow_up")}: <span className="date">{server.installments.follow_up_date ? shortDate(server.installments.follow_up_date) : "—"}</span></div></div>
              {server.installments.needs_replan && <p className="field__error" role="alert">{t("bill.replan")} ({t("bill.uncovered")}: {formatEgp(server.installments.uncovered_amount)})</p>}
              <table className="lines"><tbody>{server.installments.parts.map((p) => (
                <tr key={p.position}><td><span className="date">{shortDate(p.due_date)}</span></td><td className="cell-num">{formatEgp(p.amount)}</td>
                  <td>{p.overdue ? t("bill.overdue") : p.status === "paid" ? t("bill.part_paid") : p.status === "partial" ? t("bill.part_partial") : t("bill.part_due_status")}</td></tr>))}</tbody></table>
            </div>
          )}
        </div>

        <div className="inv-side">
          <div className="card totals">
            <div className="card__head"><div className="card__title"><Icon name="wallet" /> {t("bill.summary")}</div><div className="spacer" /><span className="caption muted">EGP</span></div>
            <div className="totals__row"><span>{t("bill.gross")}</span><span className="v">{formatEgp(fromPiasters(server ? toPiasters(server.gross) : totals.gross))}</span></div>
            {/* The server's discount already counts the line discounts and the invoice discount. */}
            <div className="totals__row totals__row--discount"><span>{t("bill.discount")}</span><span className="v">{formatEgp(fromPiasters(server ? toPiasters(server.discount) : totals.discount))}</span></div>
            <div className="totals__row"><span>{t("bill.due")}</span><span className="v">{formatEgp(fromPiasters(showTotal))}</span></div>
            <div className="totals__row totals__row--paid"><span>{t("bill.paid")}</span><span className="v">{formatEgp(fromPiasters(showPaid + amountPt))}</span></div>
            {creditPt > 0 && <div className="totals__row"><span>{t("bill.credit")}</span><span className="v">{formatEgp(fromPiasters(creditPt))}</span></div>}
            <div className="totals__row totals__row--due"><span>{t("bill.remaining")}</span><span className="v">{(() => { const r = remainingAfter(remainingPt, pay); return formatEgp(fromPiasters(Math.max(0, r ?? remainingPt))); })()}</span></div>
            {error && !reasonFor && <p className="field__error" role="alert">{error}</p>}
            {canPay && inv?.status !== "void" && (
              <div className="totals__cta">
                <button className="btn btn--glass btn--lg btn--block" type="button" disabled={busy || !open || (inv?.status === "issued" && remainingPt <= 0) || (Boolean(inv) && !billDoctor)} onClick={collect}><Icon name="check" /><span>{draft ? t("bill.collect_draft") : t("bill.collect")}</span></button>
                {draft && <button className="btn btn--secondary btn--block" type="button" disabled={busy || !open} onClick={onDraft}>{t("bill.save_draft")}</button>}
              </div>
            )}
          </div>

          {/* A collection receipt prints a payment. No payment, or a payment that collected
              nothing, means there is no receipt: printing one would show المدفوع 0.00. */}
          {receipt.data?.payment && Number(receipt.data.payment.amount) > 0 && (
            <div className="receipt-wrap">
              <div className="receipt-wrap__head"><Icon name="printer" /><span>{t("bill.receipt")}</span><span className="receipt-wrap__size">80 mm</span></div>
              {inv && inv.payments.length > 1 && (
                <select aria-label={t("bill.receipt_for")} value={receiptPayment ?? ""} onChange={(e) => setReceiptPayment(Number(e.target.value) || undefined)}>
                  <option value="">{t("bill.receipt")}</option>
                  {inv.payments.map((p) => <option key={p.id} value={p.id}>{p.kind === "refund" ? "−" : ""}{formatEgp(p.amount)} · {t(`bill.method.${p.method}` as MessageKey)}</option>)}
                </select>
              )}
              <div className="receipt-scroll scroll-area"><Receipt data={receipt.data} /></div>
              <button className="btn btn--secondary btn--sm" type="button" onClick={async () => {
                // A refund prints the voucher the patient signs: the print is recorded on the ask.
                const voucher = server?.refund_requests.find((r) => r.paid_payment !== null && r.paid_payment === receiptPayment);
                if (voucher) { try { await refunds.voucher.mutateAsync(voucher.id); } catch { /* the paper still prints */ } }
                printSurface(RECEIPT_ROLL);
              }}><Icon name="printer" /><span>{t("bill.print")}</span></button>
            </div>
          )}
        </div>
      </div>
      {reasonFor && (
        <Dialog title={reasonFor.kind === "void" ? t("bill.void") : t("bill.refund_ask")} onClose={() => { setReasonFor(null); setError(""); }}
          footer={<><button className="btn btn--secondary" type="button" onClick={() => setReasonFor(null)}>{t("bill.cancel")}</button>
            <button className="btn btn--glass" type="button" onClick={submitReason}>{reasonFor.kind === "void" ? t("bill.void_confirm") : t("bill.refund_send")}</button></>}>
          {reasonFor.kind === "refund" && (
            <div className="field"><label className="field__label" htmlFor="rf-amt">{t("bill.refund_amount")}</label>
              <input id="rf-amt" className="input input--num" value={refundAmount} onChange={(e) => setRefundAmount(e.target.value)} />
              <span className="caption muted">{t("bill.refund_note")}</span></div>
          )}
          <div className="field"><label className="field__label" htmlFor="rf-reason">{reasonFor.kind === "void" ? t("bill.void_reason") : t("bill.refund_reason")}</label>
            <input id="rf-reason" className="input" value={reasonText} onChange={(e) => setReasonText(e.target.value)} /></div>
          {error && <p className="field__error" role="alert">{error}</p>}
        </Dialog>
      )}
    </main>
  );
}
