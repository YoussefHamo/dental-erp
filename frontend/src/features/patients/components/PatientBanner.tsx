import { shortDate } from "../../../lib/format";
import { Link } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import type { Patient } from "../types";
import { Balance } from "../../billing/components/Balance";
import { formatPhone } from "../validation";

function initials(name: string): string {
  return name.trim().split(/\s+/).slice(0, 2).map((p) => p.charAt(0)).join(" ");
}

/** Header strip of the prototype's patient file: file number, age, phone, branch. Balance,
 *  insurance, doctor and last visit belong to modules that are not built yet and are left out
 *  rather than shown as made-up numbers. */
export function PatientBanner({ patient }: { patient: Patient }) {
  const born = shortDate(patient.birth_date) || null;
  return (
    <section className="pt-banner">
      <div className="pt-banner__top">
        <span className="avatar avatar--lg">{initials(patient.full_name)}</span>
        <div className="pt-banner__id">
          <h1 className="pt-banner__name">
            {patient.full_name}
            {patient.has_medical_alerts && (
              <span className="pill pt-alert-pill"><Icon name="alert" className="u-11" />{t("patients.medical_alert")}</span>
            )}
            <span className="pill pill--success"><span className="pill__dot" />{t("patients.active")}</span>
          </h1>
          <div className="pt-banner__meta">
            <span className="pt-code ltr">{patient.file_number}</span>
            <span className="pt-banner__meta-sep" />
            <span>{t("shell.branch_label")} {patient.branch.code}</span>
            {patient.age !== null && (
              <>
                <span className="pt-banner__meta-sep" />
                <span>
                  <span className="num">{patient.age}</span> {t("patients.years")}
                  {born && <> · {t("patients.born")} <span className="date">{born}</span></>}
                </span>
              </>
            )}
            <span className="pt-banner__meta-sep" />
            <span className="num ltr">{formatPhone(patient.phone)}</span>
            <span className="pt-banner__meta-sep" />
            <span>{patient.gender === "female" ? t("patients.female") : t("patients.male")}</span>
            <span className="pt-banner__meta-sep" />
            <span>{t("bill.balance_in")} <Balance patientId={patient.id} className="num" /></span>
          </div>
        </div>
        <div className="spacer" />
        <div className="pt-banner__actions">
          <button className="btn btn--glass" type="button" disabled title={t("patients.book_hint")}>
            <Icon name="calendar" /><span>{t("patients.book")}</span>
          </button>
        </div>
      </div>
      {(patient.family_of !== null || patient.company) && (
        <div className="pt-banner__facts">
          {patient.company && (
            <>
              <div className="pt-fact">
                <span className="pt-fact__key"><Icon name="shield" /> {t("patients.payer.company")}</span>
                <span className="pt-fact__val" data-testid="banner-company">{patient.company.name}</span>
              </div>
              <div className="pt-fact">
                <span className="pt-fact__key">{t("patients.payer.card")}</span>
                <span className="pt-fact__val num ltr" data-testid="banner-card">{patient.medical_card_number}</span>
              </div>
            </>
          )}
          {patient.family_of !== null && <div className="pt-fact">
            <span className="pt-fact__key"><Icon name="users" /> {t("patients.family")}</span>
            <span className="pt-fact__val">
              <Link to={`/patients/${patient.family_of}`}>{t("patients.dup.open")}</Link>
            </span>
          </div>}
        </div>
      )}
    </section>
  );
}
