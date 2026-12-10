import { useQuery } from "@tanstack/react-query";

import { t } from "../../../i18n";
import { http } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { formatEgp, fromPiasters, toPiasters } from "../money";

/** Display-only running balance: total invoiced minus total paid, computed by the server.
 *  A failure shows a dash and never blocks the page. */
export function Balance({ patientId, className }: { patientId: number; className?: string }) {
  const allowed = useMe().data?.permissions.includes("invoices.read") ?? false;
  const q = useQuery({
    enabled: allowed,
    queryKey: ["balance", patientId],
    queryFn: () => http.get<{ balance: string }>(`/patients/${patientId}/balance/`),
    retry: 1,
  });
  if (!q.data) {
    return (
      <span className={className} title={t("bill.balance_tip")} data-testid="patient-balance">—</span>
    );
  }
  // A negative balance is the patient's money the clinic holds, never a debt shown backwards.
  const neg = toPiasters(q.data.balance) < 0;
  const amount = formatEgp(neg ? fromPiasters(-toPiasters(q.data.balance)) : q.data.balance);
  return (
    <span title={t("bill.balance_tip")} data-testid="patient-balance">
      <span className={className}>{amount}</span>{" "}
      <small className="caption muted">{t("money.egp")}</small>
      {neg && <> <small className="caption muted">{t("bill.balance_credit")}</small></>}
    </span>
  );
}
