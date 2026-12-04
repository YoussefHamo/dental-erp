import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, type ReactNode } from "react";
import { useForm } from "react-hook-form";

import { t } from "../../../i18n";
import { demographicsSchema, type DemographicsValues } from "../schema";
import { maskDmy } from "../validation";
import { describedBy, Field } from "./Field";

interface Props {
  initial: DemographicsValues;
  submitLabel: string;
  pendingLabel: string;
  pending: boolean;
  /** Server messages keyed by field name; shown on the field they name. */
  fieldErrors?: Record<string, string[]>;
  /** Only the fields the user changed (for PATCH), plus all values (for create). */
  onSubmit: (all: DemographicsValues, changed: Partial<DemographicsValues>) => void;
  /** Rendered above the buttons: the duplicate warning or a save error. */
  notice?: ReactNode;
  requireDirty?: boolean;
}

export function DemographicsForm({
  initial, submitLabel, pendingLabel, pending, fieldErrors, onSubmit, notice, requireDirty,
}: Props) {
  const {
    register, handleSubmit, setError, formState: { errors, dirtyFields, isDirty },
  } = useForm<DemographicsValues>({
    resolver: zodResolver(demographicsSchema),
    defaultValues: initial,
  });

  useEffect(() => {
    for (const [key, msgs] of Object.entries(fieldErrors ?? {})) {
      if (key in initial && msgs[0]) setError(key as keyof DemographicsValues, { message: msgs[0] });
    }
  }, [fieldErrors, initial, setError]);

  const submit = (values: DemographicsValues) => {
    const changed: Partial<DemographicsValues> = {};
    for (const key of Object.keys(dirtyFields) as (keyof DemographicsValues)[]) changed[key] = values[key];
    onSubmit(values, changed);
  };
  const e = (k: keyof DemographicsValues) => errors[k]?.message;

  return (
    <form className="pt-form" onSubmit={(ev) => void handleSubmit(submit)(ev)} noValidate>
      <div className="pt-form__grid">
        <Field id="full_name" label={t("patients.field.full_name")} required error={e("full_name")}>
          <input className="input" id="full_name" autoComplete="off" {...describedBy("full_name", e("full_name"))} {...register("full_name")} />
        </Field>
        <Field id="phone_raw" label={t("patients.field.phone")} required hint={t("patients.hint.phone")} error={e("phone_raw")}>
          <input className="input input--num" id="phone_raw" inputMode="tel" autoComplete="off" {...describedBy("phone_raw", e("phone_raw"))} {...register("phone_raw")} />
        </Field>
        <Field id="phone2_raw" label={t("patients.field.phone2")} error={e("phone2_raw")}>
          <input className="input input--num" id="phone2_raw" inputMode="tel" autoComplete="off" {...describedBy("phone2_raw", e("phone2_raw"))} {...register("phone2_raw")} />
        </Field>
        <Field id="gender" label={t("patients.field.gender")} required error={e("gender")}>
          <div className="select-wrap">
            <select className="select" id="gender" {...describedBy("gender", e("gender"))} {...register("gender")}>
              <option value="">{t("patients.choose_gender")}</option>
              <option value="female">{t("patients.female")}</option>
              <option value="male">{t("patients.male")}</option>
            </select>
          </div>
        </Field>
        <Field id="birth_date" label={t("patients.field.birth_date")} error={e("birth_date")}>
          <div className="input-group">
            <input
              className="input input--num ltr"
              id="birth_date"
              inputMode="numeric"
              autoComplete="off"
              placeholder={t("patients.hint.birth")}
              maxLength={10}
              {...describedBy("birth_date", e("birth_date"))}
              {...register("birth_date", {
                onChange: (ev: { target: HTMLInputElement }) => {
                  ev.target.value = maskDmy(ev.target.value);
                },
              })}
            />
          </div>
        </Field>
        <Field id="national_id" label={t("patients.field.national_id")} hint={t("patients.hint.national_id")} error={e("national_id")}>
          <input className="input input--num" id="national_id" inputMode="numeric" autoComplete="off" {...describedBy("national_id", e("national_id"))} {...register("national_id")} />
        </Field>
        <Field id="address" label={t("patients.field.address")} error={e("address")}>
          <input className="input" id="address" autoComplete="off" {...register("address")} />
        </Field>
        <Field id="source" label={t("patients.field.source")} error={e("source")}>
          <input className="input" id="source" autoComplete="off" {...register("source")} />
        </Field>
      </div>
      {notice}
      <div className="pt-form__actions">
        <button className="btn btn--secondary" type="submit" disabled={pending || (requireDirty && !isDirty)} aria-busy={pending}>
          {pending ? pendingLabel : submitLabel}
        </button>
      </div>
    </form>
  );
}
