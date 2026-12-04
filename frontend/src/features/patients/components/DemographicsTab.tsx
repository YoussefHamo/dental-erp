import { useMemo, useState } from "react";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useUpdatePatient } from "../hooks";
import { demographicsPayload, type DemographicsValues } from "../schema";
import type { Patient } from "../types";
import { DemographicsForm } from "./DemographicsForm";
import { DuplicateWarning } from "./DuplicateWarning";
import { duplicateOf, saveMessage } from "./saveError";

export function toDemographics(p: Patient): DemographicsValues {
  return {
    full_name: p.full_name, phone_raw: p.phone_raw, phone2_raw: p.phone2_raw,
    national_id: p.national_id ?? "", birth_date: p.birth_date ?? "", gender: p.gender,
    address: p.address, source: p.source,
  };
}

export function DemographicsTab({ patient, canWrite }: { patient: Patient; canWrite: boolean }) {
  const update = useUpdatePatient(patient.id);
  const [saved, setSaved] = useState(false);
  const [last, setLast] = useState<Partial<DemographicsValues>>({});
  const initial = useMemo(() => toDemographics(patient), [patient]);
  const error = update.error;
  const dup = duplicateOf(error);

  const save = (changed: Partial<DemographicsValues>, shared = false) => {
    setSaved(false);
    setLast(changed);
    update.mutate(
      { ...demographicsPayload(changed), ...(shared ? { shared_phone_confirmed: true } : {}) },
      { onSuccess: () => setSaved(true) },
    );
  };

  if (!canWrite) {
    return <p className="caption muted pt-pad">{t("patients.err.forbidden")}</p>;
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
              onSubmit={(_all, changed) => save(changed)}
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
