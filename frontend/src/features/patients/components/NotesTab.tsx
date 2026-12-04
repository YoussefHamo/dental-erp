import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { t } from "../../../i18n";
import { useUpdatePatient } from "../hooks";
import { notesSchema, type NotesValues } from "../schema";
import type { Patient } from "../types";
import { Field } from "./Field";
import { saveMessage } from "./saveError";

export function NotesTab({ patient, canWrite }: { patient: Patient; canWrite: boolean }) {
  const update = useUpdatePatient(patient.id);
  const [saved, setSaved] = useState(false);
  const { register, handleSubmit, formState: { isDirty, errors } } = useForm<NotesValues>({
    resolver: zodResolver(notesSchema),
    defaultValues: { notes: patient.notes ?? "" },
  });
  return (
    <div className="pt-body pt-body--scroll pt-body--single">
      <div className="pt-main pt-main--scroll">
        <div className="card">
          <div className="card__head"><div className="card__title">{t("patients.tab.notes")}</div></div>
          <form
            className="card__body pt-form"
            noValidate
            onSubmit={(e) =>
              void handleSubmit((v) => {
                setSaved(false);
                update.mutate({ notes: v.notes }, { onSuccess: () => setSaved(true) });
              })(e)
            }
          >
            <Field id="notes" label={t("patients.field.notes")} error={errors.notes?.message}>
              <textarea className="input pt-textarea" id="notes" rows={6} readOnly={!canWrite} {...register("notes")} />
            </Field>
            {update.error && <p className="field__error" role="alert">{saveMessage(update.error)}</p>}
            {saved && !update.error && <p className="caption" role="status">{t("common.saved")}</p>}
            {canWrite && (
              <div className="pt-form__actions">
                <button className="btn btn--secondary" type="submit" disabled={update.isPending || !isDirty}>
                  {update.isPending ? t("common.saving") : t("common.save")}
                </button>
              </div>
            )}
          </form>
        </div>
      </div>
    </div>
  );
}
