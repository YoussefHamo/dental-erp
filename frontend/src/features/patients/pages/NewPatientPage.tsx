import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { useBranch } from "../../shell/branchContext";
import { DemographicsForm } from "../components/DemographicsForm";
import { DuplicateWarning } from "../components/DuplicateWarning";
import { duplicateOf, saveMessage } from "../components/saveError";
import { useCreatePatient } from "../hooks";
import { demographicsPayload, emptyDemographics, type DemographicsValues } from "../schema";

export function NewPatientPage() {
  const me = useMe().data;
  const { current } = useBranch();
  const navigate = useNavigate();
  const create = useCreatePatient();
  const [last, setLast] = useState<DemographicsValues | null>(null);
  if (me && !me.permissions.includes("patients.write")) return <Navigate to="/patients" replace />;

  const submit = (values: DemographicsValues, extra: { family_of?: number; shared_phone_confirmed?: boolean } = {}) => {
    setLast(values);
    create.mutate(
      { ...demographicsPayload(values), ...(current ? { branch: current.id } : {}), ...extra },
      { onSuccess: (p) => navigate(`/patients/${p.id}`) },
    );
  };
  const error = create.error;
  const dup = duplicateOf(error);

  return (
    <>
      <div className="crumb">
        <Link to="/patients">{t("patients.crumb")}</Link>
        <Icon name="chevron" className="flip-rtl" />
        <span>{t("patients.new")}</span>
      </div>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("patients.new_title")}</h1>
          {current && <p className="page-head__sub">{t("patients.new_sub").replace("%s", current.code)}</p>}
        </div>
      </div>
      <div className="card">
        <div className="card__body">
          <DemographicsForm
            initial={emptyDemographics}
            submitLabel={t("patients.create")}
            pendingLabel={t("patients.creating")}
            pending={create.isPending}
            fieldErrors={error instanceof ApiError ? error.fieldErrors : undefined}
            onSubmit={(all) => submit(all)}
            notice={
              <>
                {dup && last && (
                  <DuplicateWarning
                    details={dup}
                    busy={create.isPending}
                    onFamily={(id) => submit(last, { family_of: id })}
                    onShared={() => submit(last, { shared_phone_confirmed: true })}
                  />
                )}
                {error && !dup && <p className="field__error" role="alert">{saveMessage(error)}</p>}
              </>
            }
          />
        </div>
      </div>
    </>
  );
}
