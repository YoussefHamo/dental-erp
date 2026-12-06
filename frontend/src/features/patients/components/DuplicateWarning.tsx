import { Link } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import type { DuplicateDetails } from "../types";
import { formatPhone } from "../validation";

interface Props {
  details: DuplicateDetails;
  /** Create flow: new file linked as a family member of this patient. */
  onFamily?: (patientId: number) => void;
  /** A shared number the receptionist confirms (also the update flow). */
  onShared?: () => void;
  busy?: boolean;
}

/** Tells the receptionist the patient already exists instead of silently creating a second file.
 *  Matches from other branches arrive as a branch code only: no name, no file number. */
export function DuplicateWarning({ details, onFamily, onShared, busy }: Props) {
  const idMatch = details.matches.some((m) => m.matched_on.includes("national_id")) ||
    details.found_in_other_branches.some((m) => m.matched_on.includes("national_id"));
  const first = details.matches[0];
  return (
    <div className="dup" role="alert">
      <div className="dup__head">
        <Icon name="alert" />
        <strong>{idMatch ? t("patients.dup.title") : t("patients.dup.title_phone")}</strong>
      </div>
      <ul className="dup__list">
        {details.matches.map((m) => (
          <li key={m.id} className="dup__item">
            <span className="pt-code ltr">{m.file_number}</span>
            <span className="dup__name">{m.full_name}</span>
            <span className="num ltr muted">{formatPhone(m.phone)}</span>
            <span className="pill pill--warn">
              {m.matched_on.includes("national_id") ? t("patients.dup.matched_national_id") : t("patients.dup.matched_phone")}
            </span>
            <Link className="btn btn--soft btn--sm" to={`/patients/${m.id}`}>
              {t("patients.dup.open")}
            </Link>
          </li>
        ))}
        {details.found_in_other_branches.map((h, i) => (
          <li key={`${h.branch}-${i}`} className="dup__item">
            <span>
              {h.branch
                ? t("patients.dup.other_branch").replace("%s", h.branch)
                : t("patients.dup.other_branch_unnamed")}
            </span>
          </li>
        ))}
      </ul>
      {!details.can_override && <p className="caption muted">{t("patients.dup.id_note")}</p>}
      {details.can_override && (
        <div className="dup__actions">
          {first && onFamily && (
            <button className="btn btn--secondary btn--sm" type="button" disabled={busy} onClick={() => onFamily(first.id)}>
              {t("patients.dup.family")}
            </button>
          )}
          {onShared && (
            <button className="btn btn--ghost btn--sm" type="button" disabled={busy} onClick={onShared}>
              {t("patients.dup.shared")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
