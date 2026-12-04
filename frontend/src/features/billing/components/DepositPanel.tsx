import { useState } from "react";

import { t, type MessageKey } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { billError } from "../errors";
import { useAdvances, useMoneyActions } from "../hooks";
import { formatEgp, parseAmountInput } from "../money";
import { METHODS, type Method } from "../types";
import { isoToDmy } from "../../patients/validation";

/** Money the patient leaves before there is an invoice (MONEY-RULES 31). */
export function DepositPanel({ patientId }: { patientId: number }) {
  const perms = useMe().data?.permissions ?? [];
  const canWrite = perms.includes("invoices.write");
  const q = useAdvances(patientId, perms.includes("invoices.read"));
  const { deposit } = useMoneyActions(patientId);
  const [method, setMethod] = useState<Method>("cash");
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  if (!perms.includes("invoices.read")) return null;
  const rows = q.data ?? [];
  const clean = parseAmountInput(amount);
  const needsReference = method !== "cash" && reference.trim() === "";
  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">{t("pt.money.deposit")}</div>
        <div className="spacer" />
        <span className="caption muted">{t("pt.money.deposit_hint")}</span>
      </div>
      <table className="lines">
        <thead>
          <tr>
            <th>{t("bill.date")}</th>
            <th>{t("bill.method")}</th>
            <th>{t("pt.money.deposit_reference")}</th>
            <th className="cell-num">{t("bill.due")}</th>
            <th className="cell-num">{t("pt.money.deposit_left")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td colSpan={5} className="muted">{t("pt.money.deposit_empty")}</td>
            </tr>
          )}
          {rows.map((a) => (
            <tr key={a.id}>
              <td><span className="num">{isoToDmy(a.received_at.slice(0, 10))}</span></td>
              <td>{t(`bill.method.${a.method}` as MessageKey)}</td>
              <td>{a.reference || "—"}</td>
              <td className="cell-num">{formatEgp(a.amount)}</td>
              <td className="cell-num" data-testid={`left-${a.id}`}>{formatEgp(a.left)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {canWrite && (
        <div className="form-row pt-pad">
          <label>
            {t("bill.method")}
            <select aria-label={t("bill.method")} value={method} onChange={(e) => setMethod(e.target.value as Method)}>
              {METHODS.map((m) => (
                <option key={m} value={m}>{t(`bill.method.${m}` as MessageKey)}</option>
              ))}
            </select>
          </label>
          <label>
            {t("pt.money.deposit_amount")}
            <input
              aria-label={t("pt.money.deposit_amount")}
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </label>
          <label>
            {t("pt.money.deposit_reference")}
            <input
              aria-label={t("pt.money.deposit_reference")}
              value={reference}
              onChange={(e) => setReference(e.target.value)}
            />
          </label>
          <button
            type="button"
            className="btn btn--glass btn--sm"
            disabled={!clean || needsReference || deposit.isPending}
            onClick={() =>
              deposit.mutate(
                { method, amount: clean as string, reference: reference.trim() },
                { onSuccess: () => { setAmount(""); setReference(""); } },
              )
            }
          >
            {t("pt.money.deposit_action")}
          </button>
        </div>
      )}
      {deposit.isError && <p className="lock-note" role="alert">{billError(deposit.error)}</p>}
    </div>
  );
}
