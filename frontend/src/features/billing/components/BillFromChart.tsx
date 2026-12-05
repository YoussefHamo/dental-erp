import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError } from "../../../lib/http";

import { t } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { billError } from "../errors";
import { useBillable, useMoneyActions } from "../hooks";
import { formatEgp, fromPiasters, toPiasters } from "../money";

/** Completed procedures the patient still owes for, billed into one invoice (MONEY-RULES 30). */
export function BillFromChart({ patientId }: { patientId: number }) {
  const perms = useMe().data?.permissions ?? [];
  const canWrite = perms.includes("invoices.write");
  const q = useBillable(patientId, perms.includes("invoices.read"));
  const { fromChart } = useMoneyActions(patientId);
  const navigate = useNavigate();
  const [picked, setPicked] = useState<number[]>([]);
  if (!perms.includes("invoices.read")) return null;
  const rows = q.data ?? [];
  const toggle = (id: number) =>
    setPicked((old) => (old.includes(id) ? old.filter((x) => x !== id) : [...old, id]));
  const chosen = rows.filter((r) => picked.includes(r.id));
  const total = chosen.reduce((sum, r) => sum + toPiasters(r.patient_share), 0);
  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">{t("pt.money.billable")}</div>
        <div className="spacer" />
        {canWrite && (
          <button
            type="button"
            className="btn btn--glass btn--sm"
            disabled={picked.length === 0 || fromChart.isPending}
            onClick={() =>
              fromChart.mutate(
                { entries: picked },
                {
                  onSuccess: (inv) => {
                    setPicked([]);
                    navigate(`/invoices/${inv.id}`);
                  },
                },
              )
            }
          >
            {t("pt.money.billable_action")}
          </button>
        )}
      </div>
      {rows.length > 0 && <p className="caption muted pt-pad">{t("pt.money.billable_hint")}</p>}
      <table className="lines">
        <thead>
          <tr>
            <th aria-label={t("pt.money.billable_action")} />
            <th>{t("pt.money.billable_tooth")}</th>
            <th>{t("pt.money.billable_type")}</th>
            <th className="cell-num">{t("pt.money.billable_share")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td colSpan={4} className="muted">{t("pt.money.billable_empty")}</td>
            </tr>
          )}
          {rows.map((r) => (
            <tr key={r.id}>
              <td>
                <input
                  type="checkbox"
                  aria-label={`${r.name_ar} ${r.tooth}`}
                  checked={picked.includes(r.id)}
                  disabled={!canWrite}
                  onChange={() => toggle(r.id)}
                />
              </td>
              <td><span className="num ltr">{r.tooth}</span></td>
              <td>{r.name_ar}</td>
              <td className="cell-num" data-testid={`share-${r.id}`}>{formatEgp(r.patient_share)}</td>
            </tr>
          ))}
        </tbody>
        {rows.length > 0 && (
          <tfoot>
            <tr>
              <td colSpan={3}>{t("pt.money.billable_total")}</td>
              <td className="cell-num" data-testid="billable-total">{formatEgp(fromPiasters(total))}</td>
            </tr>
          </tfoot>
        )}
      </table>
      {fromChart.isError && (
        <p className="lock-note" role="alert">
          {billError(fromChart.error)}
          {/* The same shape as the shift close: name what blocks the cashier and put them on it. */}
          {fromChart.error instanceof ApiError &&
            fromChart.error.code === "entry_already_invoiced" &&
            typeof fromChart.error.details.invoice === "number" && (
              <>
                {" "}
                <Link
                  to={`/invoices/${fromChart.error.details.invoice}`}
                  data-testid="blocked-invoice"
                >
                  {t("bill.open_invoice")}
                </Link>
              </>
            )}
        </p>
      )}
    </div>
  );
}
