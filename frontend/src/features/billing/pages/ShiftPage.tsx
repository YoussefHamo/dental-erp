import { useState } from "react";
import { Link } from "react-router-dom";

import { t, type MessageKey } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useBranch } from "../../shell/branchContext";
import { billError } from "../errors";
import { CloseDrawer } from "../components/CloseDrawer";
import { useBranchCounters, useCurrentShift, useShiftActions } from "../hooks";
import { formatEgp, parseAmountInput, toPiasters } from "../money";
import { METHODS } from "../types";

export function varianceLabel(variancePt: number): MessageKey {
  return variancePt < 0 ? "shift.short" : variancePt > 0 ? "shift.over" : "shift.even";
}

export function ShiftPage() {
  const { current } = useBranch();
  const shift = useCurrentShift(current?.id);
  const { open } = useShiftActions(current?.id ?? 0);
  const counters = useBranchCounters(current?.id);
  const [float, setFloat] = useState("");
  const [counter, setCounter] = useState<string>("");
  const [counterError, setCounterError] = useState("");
  const [error, setError] = useState("");
  const counterRows = counters.data ?? [];
  // A branch that runs counters has no "بدون كونتر" answer: the server refuses that drawer with
  // counter_required, so offering it only teaches the cashier a move that cannot work (Main, 7 Dec).
  // The field starts on the first counter, which is the one the cashier is standing at in practice.
  const counterValue = counter || (counterRows.length ? String(counterRows[0]!.id) : "");
  const [done, setDone] = useState<{ variance: string | null } | null>(null);
  const s = shift.data;

  return (
    <>
      <div className="card">
        <div className="card__head">
          <div className="card__title">
            {s ? t("shift.title") : t("shift.open_title")}
            {current && <> · <span className="muted">{t("shell.branch_label")} {current.name_ar}</span></>}
          </div>
        </div>
        {error && <p className="field__error" role="alert">{error}</p>}
        {shift.isError && (
          // Not knowing whether a drawer is open is not the same as there being none: the open
          // form is the money door, and a cashier with a running shift must not be invited
          // through it (Youssef, 6 Dec).
          <div className="pay__body" data-testid="shift-load-error">
            <p className="field__error" role="alert">{t("shift.load_error")}</p>
            <button className="btn btn--secondary btn--sm" type="button" onClick={() => shift.refetch()}>
              {t("common.retry")}
            </button>
          </div>
        )}
        {!s && !shift.isPending && !shift.isError && (
          <div className="pay__body">
            <div className="pay__col">
              {counterRows.length > 0 && (
                <div className="field">
                  <label className="field__label" htmlFor="shift-counter">{t("shift.counter")}</label>
                  <div className="select-wrap">
                    <select
                      className="select"
                      id="shift-counter"
                      value={counterValue}
                      aria-invalid={counterError ? true : undefined}
                      aria-describedby={counterError ? "shift-counter-error" : undefined}
                      onChange={(e) => { setCounter(e.target.value); setCounterError(""); }}
                    >
                      {counterRows.map((row) => (
                        <option key={row.id} value={String(row.id)}>{row.name}</option>
                      ))}
                    </select>
                  </div>
                  {counterError ? (
                    <p className="field__error" id="shift-counter-error" role="alert">{counterError}</p>
                  ) : (
                    <span className="field__hint">{t("shift.counter_hint")}</span>
                  )}
                </div>
              )}
              <div className="field">
                <label className="field__label" htmlFor="shift-float">{t("shift.float")}</label>
                <div className="input-group"><input id="shift-float" className="input input--num" inputMode="decimal" value={float} onChange={(e) => setFloat(e.target.value)} /><span className="input-group__suffix">{t("money.egp")}</span></div>
              </div>
              <div>
                <button className="btn btn--glass" type="button" disabled={open.isPending || counters.isPending}
                  onClick={() => {
                    const v = parseAmountInput(float || "0");
                    if (!v) return setError(t("bill.bad_amount"));
                    setError("");
                    setCounterError("");
                    open.mutate(
                      { opening_float: v, counter: counterValue ? Number(counterValue) : null },
                      {
                        onError: (e) => {
                          // The counter is the thing to fix, so the refusal belongs on the counter field
                          // and says what the server said - not a banner about the amount and the reason
                          // (Main, 7 Dec). With no counter field to put it under, it goes to the banner.
                          const aboutCounter =
                            e instanceof ApiError && (e.code === "counter_required" || Boolean(e.fieldErrors.counter));
                          if (aboutCounter && counterRows.length > 0) {
                            return setCounterError(e.message || t("shift.err.counter_required"));
                          }
                          if (aboutCounter) return setError(e.message || t("shift.err.counter_required"));
                          setError(billError(e));
                        },
                      },
                    );
                  }}>{t("shift.open")}</button>
              </div>
            </div>
            <div className="pay__col">
              <p className="muted">{t("shift.none")}</p>
            </div>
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
              <CloseDrawer shift={s} onClosed={(closed) => setDone({ variance: closed.variance })} />
            </div>
          </div>
        )}
        {done && <p role="status">{t("shift.closed")}: {t("shift.variance")} <span className="num">{formatEgp(done.variance ?? "0.00")}</span></p>}
      </div>
    </>
  );
}
