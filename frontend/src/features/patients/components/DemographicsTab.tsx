import { shortDate } from "../../../lib/format";
import { useMemo, useState } from "react";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useUpdatePatient } from "../hooks";
import { formatPhone, isoToDmy } from "../validation";
import { demographicsPayload, type DemographicsValues } from "../schema";
import type { Patient } from "../types";
import { DemographicsForm } from "./DemographicsForm";
import { DuplicateWarning } from "./DuplicateWarning";
import { duplicateOf, saveMessage } from "./saveError";

/** "100.00" from the API reads as "100" in the form and on the file. */
export const coverageInput = (value: string) => String(Number(value));

export function toDemographics(p: Patient): DemographicsValues {
  return {
    full_name: p.full_name, phone_raw: p.phone_raw, phone2_raw: p.phone2_raw,
    national_id: p.national_id ?? "", birth_date: isoToDmy(p.birth_date), gender: p.gender,
    address: p.address, source: p.source,
    corporate: p.payer_type === "corporate", company: p.company ? String(p.company.id) : "",
    medical_card_number: p.medical_card_number, coverage_percent: coverageInput(p.coverage_percent),
    payer_change_reason: "",
  };
}

export function DemographicsTab({ patient, canWrite }: { patient: Patient; canWrite: boolean }) {
  const update = useUpdatePatient(patient.id);
  const [saved, setSaved] = useState(false);
  const [last, setLast] = useState<Partial<DemographicsValues>>({});
  const initial = useMemo(() => toDemographics(patient), [patient]);
  const error = update.error;
  const dup = duplicateOf(error);

  const save = (changed: Partial<DemographicsValues>, shared = false, all?: DemographicsValues) => {
    setSaved(false);
    setLast(changed);
    update.mutate(
      { ...demographicsPayload(changed, all), ...(shared ? { shared_phone_confirmed: true } : {}) },
      { onSuccess: () => setSaved(true) },
    );
  };

  if (!canWrite) {
    const rows: [string, string][] = [
      [t("patients.field.full_name"), patient.full_name],
      [t("patients.field.phone"), formatPhone(patient.phone)],
      [t("patients.field.phone2"), formatPhone(patient.phone2)],
      [t("patients.field.gender"), patient.gender === "female" ? t("patients.female") : t("patients.male")],
      [t("patients.field.birth_date"), shortDate(patient.birth_date)],
      [t("patients.field.national_id"), patient.national_id ?? ""],
      [t("patients.field.address"), patient.address],
      [t("patients.field.source"), patient.source],
      [t("patients.payer.title"), patient.company ? patient.company.name : t("patients.payer.cash")],
      ...(patient.company
        ? ([
            [t("patients.payer.card"), patient.medical_card_number],
            ...(patient.company.kind === "percent"
              ? []
              : [[t("patients.payer.coverage"), `${coverageInput(patient.coverage_percent)}%`]]),
          ] as [string, string][])
        : []),
    ];
    return (
      <div className="pt-body pt-body--scroll pt-body--single">
        <div className="card">
          <div className="card__head"><div className="card__title">{t("patients.demographics")}</div></div>
          <div className="card__body">
            {rows.map(([k, v]) => (
              <div key={k} className="kv"><span className="kv__k">{k}</span><span className="kv__v num">{v || "—"}</span></div>
            ))}
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="pt-body pt-body--scroll pt-body--single">
      <div className="pt-main pt-main--scroll">
        <div className="card">
          <div className="card__head"><div className="card__title">{t("patients.demographics")}</div></div>
          <div className="card__body">
            <DemographicsForm
              key={patient.updated_at}
              initial={initial}
              submitLabel={t("common.save")}
              pendingLabel={t("common.saving")}
              pending={update.isPending}
              requireDirty
              fieldErrors={error instanceof ApiError ? error.fieldErrors : undefined}
              onSubmit={(all, changed) => save(changed, false, all)}
              currentCompany={patient.company}
              notice={
                <>
                  {dup && <DuplicateWarning details={dup} busy={update.isPending} onShared={() => save(last, true)} />}
                  {error && !dup && <p className="field__error" role="alert">{saveMessage(error)}</p>}
                  {saved && !error && <p className="caption" role="status">{t("common.saved")}</p>}
                </>
              }
            />
          </div>
        </div>
      </div>
    </div>
  );
}
