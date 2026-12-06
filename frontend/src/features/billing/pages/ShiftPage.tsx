import { useState } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "../../../lib/http";

import { t, type MessageKey } from "../../../i18n";
import { useBranch } from "../../shell/branchContext";
import { billError } from "../errors";
import { useBranchCounters, useCurrentShift, useShiftActions } from "../hooks";
import { formatEgp, fromPiasters, parseAmountInput, toPiasters } from "../money";
import { METHODS } from "../types";

export function varianceLabel(variancePt: number): MessageKey {
  return variancePt < 0 ? "shift.short" : variancePt > 0 ? "shift.over" : "shift.even";
}

export function ShiftPage() {
  const { current } = useBranch();
  const shift = useCurrentShift(current?.id);
  const { open, close } = useShiftActions(current?.id ?? 0);
  const counters = useBranchCounters(current?.id);
  const [float, setFloat] = useState("");
  const [counter, setCounter] = useState<string>("");
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [blocked, setBlocked] = useState(false);
  const s = shift.data;
  const countedOk = parseAmountInput(counted);
  const variancePt = s && countedOk ? toPiasters(countedOk) - toPiasters(s.expected_cash) : null;
  const done = close.data;

  return (
    <main className="page">
      <div className="card">
        <div className="card__head"><div className="card__title">{s ? t("shift.title") : t("shift.open_title")}</div></div>
        {error && (
          <p className="field__error" role="alert">
            {error}
            {blocked && s && (
              <>
                {" "}
                {/* The block is the feature: name what stands in the way and put the cashier on it. */}
                <Link to={`/invoices?shift=${s.id}&status=draft`} data-testid="blocked-drafts">
                  {t("shift.open_drafts")}
                  {s.drafts > 0 ? ` (${s.drafts})` : ""}
                </Link>
              </>
            )}
          </p>
        )}
        {!s && !shift.isPending && (
          <div className="pay__body">
            {(counters.data?.length ?? 0) > 0 && (
              <div className="field">
                <label className="field__label" htmlFor="shift-counter">{t("shift.counter")}</label>
                <div className="select-wrap">
                  <select
                    className="select"
                    id="shift-counter"
                    value={counter}
                    onChange={(e) => setCounter(e.target.value)}
                  >
                    <option value="">{t("shift.no_counter")}</option>
                    {(counters.data ?? []).map((row) => (
                      <option key={row.id} value={String(row.id)}>{row.name}</option>
                    ))}
                  </select>
                </div>
                <span className="field__hint">{t("shift.counter_hint")}</span>
              </div>
            )}
            <div className="field">
              <label className="field__label" htmlFor="shift-float">{t("shift.float")}</label>
              <div className="input-group"><input id="shift-float" className="input input--num" inputMode="decimal" value={float} onChange={(e) => setFloat(e.target.value)} /><span className="input-group__suffix">EGP</span></div>
            </div>
            <button className="btn btn--glass" type="button" disabled={open.isPending}
              onClick={() => { const v = parseAmountInput(float || "0"); if (!v) return setError(t("bill.bad_amount")); setError(""); open.mutate({ opening_float: v, counter: counter ? Number(counter) : null }, { onError: (e) => setError(billError(e)) }); }}>{t("shift.open")}</button>
            <p className="muted">{t("shift.none")}</p>
          </div>
        )}
        {s && (
          <div className="pay__body">
            <div className="pay__col">
              <div className="totals__row"><span>{t("shift.cashier")}</span><span className="v">{s.cashier.full_name}</span></div>
              {s.counter && (
                <div className="totals__row"><span>{t("shift.counter")}</span><span className="v">{s.counter.name}</span></div>
              )}
              {/* A drawer with no counter is not an empty drawer: it is a drawer that cannot see
                  its own bills. Say so here, where the counter would be, not on the invoice list
                  as "nothing owed" (reviewer, 6 Dec). */}
              {s.needs_counter && (
                <p className="lock-note" role="status" data-testid="shift-needs-counter">
                  {t("shift.needs_counter")}
                </p>
              )}
              <div className="totals__row"><span>{t("shift.float")}</span><span className="v">{formatEgp(s.opening_float)}</span></div>
              <div className="totals__row"><span>{t("shift.cash_collected")}</span><span className="v">{formatEgp(s.cash_collected)}</span></div>
              <div className="totals__row"><span>{t("shift.cash_refunded")}</span><span className="v">{formatEgp(s.cash_refunded)}</span></div>
              <div className="totals__row"><span>{t("shift.cash_deposits")}</span><span className="v" data-testid="cash-deposits">{formatEgp(s.cash_deposits ?? "0.00")}</span></div>
              <div className="totals__row totals__row--due"><span>{t("shift.expected")}</span><span className="v" data-testid="expected">{formatEgp(s.expected_cash)}</span></div>
              <div className="pay__label">{t("shift.by_method")}</div>
              {METHODS.filter((m) => m !== "cash").map((m) => (
                <div className="totals__row" key={m}>
                  <span>
                    {t(`bill.method.${m}` as MessageKey)}
                    {toPiasters(s.by_method[m].deposits ?? "0.00") > 0 && (
                      <span className="muted"> · {t("shift.deposits_short")} {formatEgp(s.by_method[m].deposits)}</span>
                    )}
                  </span>
                  <span className="v">{formatEgp(s.by_method[m].net)}</span>
                </div>
              ))}
              <div className="totals__row"><span>{t("shift.late")}</span><span className="v">{s.late_collections.count} · {formatEgp(s.late_collections.total)}</span></div>
              <div className="totals__row"><span>{t("shift.late_refunds")}</span><span className="v">{s.late_refunds.count} · {formatEgp(s.late_refunds.total)}</span></div>
              <div className="totals__row"><span>{t("shift.invoices")}</span><span className="v num">{s.invoices_issued}</span></div>
              <div className="totals__row">
                <span>{t("shift.drafts")}</span>
                <span className="v num">
                  {s.drafts > 0 ? (
                    <Link to={`/invoices?shift=${s.id}&status=draft`} data-testid="shift-drafts">
                      {s.drafts}
                    </Link>
                  ) : (
                    s.drafts
                  )}
                </span>
              </div>
            </div>
            <div className="pay__col">
              <div className="field">
                <label className="field__label" htmlFor="shift-counted">{t("shift.counted")}</label>
                <div className="input-group"><input id="shift-counted" className="input input--num" inputMode="decimal" value={counted} onChange={(e) => setCounted(e.target.value)} /><span className="input-group__suffix">EGP</span></div>
              </div>
              {variancePt !== null && <p role="status" data-testid="variance">{t("shift.variance")}: <b className="num">{formatEgp(fromPiasters(variancePt))}</b> ({t(varianceLabel(variancePt))})</p>}
              <div className="field">
                <label className="field__label" htmlFor="shift-note">{t("shift.note")}</label>
                <input id="shift-note" className="input" value={note} onChange={(e) => setNote(e.target.value)} />
              </div>
              <p className="lock-note">{t("shift.close_note")}</p>
              <button className="btn btn--glass" type="button" disabled={close.isPending || !countedOk}
                onClick={() => {
                  setError("");
                  setBlocked(false);
                  close.mutate(
                    { id: s.id, counted_cash: countedOk as string, note },
                    {
                      onError: (e) => {
                        setBlocked(e instanceof ApiError && e.code === "shift_has_drafts");
                        setError(billError(e));
                      },
                    },
                  );
                }}>{t("shift.close")}</button>
            </div>
          </div>
        )}
        {done && <p role="status">{t("shift.closed")}: {t("shift.variance")} <span className="num">{formatEgp(done.variance ?? "0.00")}</span></p>}
      </div>
    </main>
  );
}
