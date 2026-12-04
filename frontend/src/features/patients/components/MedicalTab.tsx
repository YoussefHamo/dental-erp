import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useUpdatePatient } from "../hooks";
import { medicalSchema, triFromApi, triToApi, type MedicalValues } from "../schema";
import type { Patient } from "../types";
import { Field } from "./Field";
import { saveMessage } from "./saveError";

type MedicalPatient = Patient & Required<Pick<Patient, "allergies" | "chronic_conditions" | "current_medication" | "is_pregnant" | "is_smoker" | "medical_notes">>;

const triLabel = (v: boolean | null) => (v === null ? t("common.not_asked") : v ? t("common.yes") : t("common.no"));
const lines = (s: string) => s.split(/\r?\n|،|,/).map((x) => x.trim()).filter(Boolean);

function View({ p, onEdit, canWrite }: { p: MedicalPatient; onEdit: () => void; canWrite: boolean }) {
  const empty = !p.allergies && !p.chronic_conditions && !p.current_medication && !p.medical_notes &&
    p.is_pregnant === null && p.is_smoker === null;
  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title"><Icon name="history" /> {t("patients.tab.medical")}</div>
        <div className="spacer" />
        {canWrite && (
          <button className="icon-btn icon-btn--sm" type="button" aria-label={t("common.edit")} onClick={onEdit}>
            <Icon name="pencil" />
          </button>
        )}
      </div>
      {empty && <p className="caption muted pt-pad">{t("patients.medical.empty")}</p>}
      <div className="hist-block">
        <div className="hist-key">{t("patients.field.allergies")}</div>
        {p.allergies ? (
          <div className="alert-box"><Icon name="alert" /><div>{p.allergies}</div></div>
        ) : (
          <span className="caption muted">{t("patients.medical.no_allergies")}</span>
        )}
      </div>
      <div className="hist-block">
        <div className="hist-key">{t("patients.field.chronic")}</div>
        {lines(p.chronic_conditions).length ? (
          <div className="chip-list">
            {lines(p.chronic_conditions).map((c) => (
              <span key={c} className="chip chip--warn"><Icon name="alert" className="u-11" />{c}</span>
            ))}
          </div>
        ) : (
          <span className="caption muted">{t("common.none")}</span>
        )}
      </div>
      <div className="hist-block">
        <div className="hist-key">{t("patients.field.medication")}</div>
        {lines(p.current_medication).length ? (
          lines(p.current_medication).map((m) => (
            <div key={m} className="kv"><span className="kv__v">{m}</span></div>
          ))
        ) : (
          <span className="caption muted">{t("common.none")}</span>
        )}
      </div>
      <div className="hist-block">
        <div className="hist-key">{t("patients.medical.prechecks")}</div>
        <div className="kv"><span className="kv__k">{t("patients.field.smoker")}</span><span className="kv__v">{triLabel(p.is_smoker)}</span></div>
        {p.gender === "female" && (
          <div className="kv"><span className="kv__k">{t("patients.field.pregnant")}</span><span className="kv__v">{triLabel(p.is_pregnant)}</span></div>
        )}
        {p.medical_notes && <div className="kv"><span className="kv__k">{t("patients.field.medical_notes")}</span><span className="kv__v">{p.medical_notes}</span></div>}
      </div>
    </div>
  );
}

function Edit({ p, onDone }: { p: MedicalPatient; onDone: () => void }) {
  const update = useUpdatePatient(p.id);
  const { register, handleSubmit, formState: { errors } } = useForm<MedicalValues>({
    resolver: zodResolver(medicalSchema),
    defaultValues: {
      allergies: p.allergies, chronic_conditions: p.chronic_conditions,
      current_medication: p.current_medication, is_pregnant: triFromApi(p.is_pregnant),
      is_smoker: triFromApi(p.is_smoker), medical_notes: p.medical_notes,
    },
  });
  const submit = (v: MedicalValues) =>
    update.mutate(
      {
        allergies: v.allergies, chronic_conditions: v.chronic_conditions,
        current_medication: v.current_medication, medical_notes: v.medical_notes,
        is_smoker: triToApi(v.is_smoker), is_pregnant: p.gender === "female" ? triToApi(v.is_pregnant) : null,
      },
      { onSuccess: onDone },
    );
  const tri = (id: "is_smoker" | "is_pregnant", label: string) => (
    <Field id={id} label={label}>
      <div className="select-wrap">
        <select className="select" id={id} {...register(id)}>
          <option value="">{t("common.not_asked")}</option>
          <option value="yes">{t("common.yes")}</option>
          <option value="no">{t("common.no")}</option>
        </select>
      </div>
    </Field>
  );
  return (
    <div className="card">
      <div className="card__head"><div className="card__title"><Icon name="history" /> {t("patients.tab.medical")}</div></div>
      <form className="card__body pt-form" onSubmit={(e) => void handleSubmit(submit)(e)} noValidate>
        <Field id="allergies" label={t("patients.field.allergies")} error={errors.allergies?.message}>
          <textarea className="input pt-textarea" id="allergies" rows={2} {...register("allergies")} />
        </Field>
        <Field id="chronic_conditions" label={t("patients.field.chronic")}>
          <textarea className="input pt-textarea" id="chronic_conditions" rows={2} {...register("chronic_conditions")} />
        </Field>
        <Field id="current_medication" label={t("patients.field.medication")}>
          <textarea className="input pt-textarea" id="current_medication" rows={2} {...register("current_medication")} />
        </Field>
        <div className="pt-form__grid">
          {tri("is_smoker", t("patients.field.smoker"))}
          {p.gender === "female" && tri("is_pregnant", t("patients.field.pregnant"))}
        </div>
        <Field id="medical_notes" label={t("patients.field.medical_notes")}>
          <textarea className="input pt-textarea" id="medical_notes" rows={3} {...register("medical_notes")} />
        </Field>
        {update.error instanceof ApiError && <p className="field__error" role="alert">{saveMessage(update.error)}</p>}
        <div className="pt-form__actions">
          <button className="btn btn--secondary" type="submit" disabled={update.isPending} aria-busy={update.isPending}>
            {update.isPending ? t("common.saving") : t("common.save")}
          </button>
          <button className="btn btn--ghost" type="button" onClick={onDone}>{t("common.cancel")}</button>
        </div>
      </form>
    </div>
  );
}

export function MedicalTab({ patient, canWrite }: { patient: Patient; canWrite: boolean }) {
  const [editing, setEditing] = useState(false);
  if (!patient.can_read_medical) {
    return <p className="caption muted pt-pad" role="note">{t("patients.medical.forbidden")}</p>;
  }
  const medical: MedicalPatient = {
    ...patient,
    allergies: patient.allergies ?? "",
    chronic_conditions: patient.chronic_conditions ?? "",
    current_medication: patient.current_medication ?? "",
    is_pregnant: patient.is_pregnant ?? null,
    is_smoker: patient.is_smoker ?? null,
    medical_notes: patient.medical_notes ?? "",
  };
  return (
    <div className="pt-body pt-body--scroll pt-body--single">
      <div className="pt-main pt-main--scroll">
        {editing ? <Edit p={medical} onDone={() => setEditing(false)} /> : <View p={medical} canWrite={canWrite} onEdit={() => setEditing(true)} />}
      </div>
    </div>
  );
}
