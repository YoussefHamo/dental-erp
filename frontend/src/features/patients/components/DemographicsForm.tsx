import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, type ReactNode } from "react";
import { useForm, useWatch } from "react-hook-form";

import { t } from "../../../i18n";
import { useCompanies } from "../../insurance/hooks";
import type { Company } from "../../insurance/types";
import { demographicsSchema, normalizeCard, percentValue, type DemographicsValues } from "../schema";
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
  /** The patient's current company (edit): kept in the list even when it is no longer active. */
  currentCompany?: Company | null;
}

export function DemographicsForm({
  initial, submitLabel, pendingLabel, pending, fieldErrors, onSubmit, notice, requireDirty, currentCompany,
}: Props) {
  const {
    register, handleSubmit, setError, control, formState: { errors, dirtyFields, isDirty },
  } = useForm<DemographicsValues>({
    resolver: zodResolver(demographicsSchema),
    defaultValues: initial,
  });

  useEffect(() => {
    for (const [key, msgs] of Object.entries(fieldErrors ?? {})) {
      if (key in initial && msgs[0]) setError(key as keyof DemographicsValues, { message: msgs[0] });
    }
  }, [fieldErrors, initial, setError]);

  const corporate = useWatch({ control, name: "corporate" });
  const company = useWatch({ control, name: "company" });
  const cardRaw = useWatch({ control, name: "medical_card_number" });
  const coverageRaw = useWatch({ control, name: "coverage_percent" });
  const companies = useCompanies(corporate);
  const options: { id: number; name: string; active: boolean; kind?: string }[] = (
    companies.data ?? []
  )
    .filter((c) => c.is_active)
    .map((c) => ({ id: c.id, name: c.name, active: true, kind: c.kind }));
  if (currentCompany && !options.some((o) => o.id === currentCompany.id)) {
    options.push({
      id: currentCompany.id,
      name: currentCompany.name,
      active: currentCompany.is_active,
      kind: currentCompany.kind,
    });
  }
  // A percent company takes its share of the center price: the card carries no percent of its own.
  const percentCompany = options.find((o) => String(o.id) === company)?.kind === "percent";
  const editing = requireDirty === true;
  const cardNow = normalizeCard(cardRaw);
  const needsReason =
    editing &&
    (initial.corporate !== corporate ||
      (corporate &&
        (initial.company !== company ||
          normalizeCard(initial.medical_card_number) !== cardNow ||
          percentValue(initial.coverage_percent) !== percentValue(coverageRaw ?? "100"))));

  const submit = (values: DemographicsValues) => {
    if (needsReason && values.payer_change_reason.trim().length < 3) {
      setError("payer_change_reason", { message: t("patients.err.payer_reason") });
      return;
    }
    const changed: Partial<DemographicsValues> = {};
    for (const key of Object.keys(dirtyFields) as (keyof DemographicsValues)[]) (changed as Record<string, unknown>)[key] = values[key];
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
          <input
              className="input input--num"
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
        <div className="field" style={{ gridColumn: "1 / -1" }}>
          <label className="check" htmlFor="corporate">
            <input type="checkbox" id="corporate" {...register("corporate")} />
            <span>{t("patients.payer.corporate")}</span>
          </label>
        </div>
        {corporate && (
          <>
            <Field id="company" label={t("patients.payer.company")} required error={e("company")}>
              <div className="select-wrap">
                <select className="select" id="company" {...describedBy("company", e("company"))} {...register("company")}>
                  <option value="">{t("patients.payer.choose")}</option>
                  {options.map((o) => <option key={o.id} value={o.id}>{o.name}{o.active ? "" : ` (${t("patients.payer.company_inactive")})`}</option>)}
                </select>
              </div>
              {companies.data && options.length === 0 && <span className="field__hint">{t("patients.payer.no_companies")}</span>}
            </Field>
            {company && (
              <>
                <Field id="medical_card_number" label={t("patients.payer.card")} required hint={t("patients.payer.card_hint")} error={e("medical_card_number")}>
                  <input className="input input--num ltr" id="medical_card_number" dir="ltr" autoComplete="off" {...describedBy("medical_card_number", e("medical_card_number"))} {...register("medical_card_number")} />
                </Field>
                {!percentCompany && (
                  <Field id="coverage_percent" label={t("patients.payer.coverage")} hint={t("patients.payer.coverage_hint")} error={e("coverage_percent")}>
                    <input className="input input--num" id="coverage_percent" inputMode="decimal" autoComplete="off" {...describedBy("coverage_percent", e("coverage_percent"))} {...register("coverage_percent")} />
                  </Field>
                )}
              </>
            )}
          </>
        )}
        {needsReason && (
          <Field id="payer_change_reason" label={t("patients.payer.reason")} required hint={t("patients.payer.reason_hint")} error={e("payer_change_reason")}>
            <input className="input" id="payer_change_reason" autoComplete="off" {...register("payer_change_reason")} />
          </Field>
        )}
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
