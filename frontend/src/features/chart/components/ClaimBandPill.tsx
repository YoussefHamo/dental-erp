import { t } from "../../../i18n";
import type { ClaimBand } from "../types";

/**
 * The chart's claim colour, read off the money (Youssef, 7 Dec).
 *
 * Green only when the company covers the whole price, yellow when the patient carries any share -
 * a ninety percent approval is yellow, because the patient still pays - blue while the request is
 * out and unanswered, red on a rejection, and the muted dash when nobody ever asked.
 */
const PILL: Record<Exclude<ClaimBand, "none">, string> = {
  waiting: "pill--info",
  full: "pill--success",
  share: "pill--warn",
  rejected: "pill--danger",
};

const LABEL: Record<Exclude<ClaimBand, "none">, Parameters<typeof t>[0]> = {
  waiting: "chart.band.waiting",
  full: "chart.band.full",
  share: "chart.band.share",
  rejected: "chart.band.rejected",
};

export function ClaimBandPill({ band }: { band: ClaimBand }) {
  if (band === "none") return <span className="muted">{t("pt.chart.claim_none")}</span>;
  return <span className={`pill ${PILL[band]}`}>{t(LABEL[band])}</span>;
}
