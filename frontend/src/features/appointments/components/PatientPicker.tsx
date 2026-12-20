import { useState } from "react";

import { Button } from "../../../design-system/Button";
import { ErrorBanner } from "../../../design-system/ErrorBanner";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useCreatePatient, usePatientSearch } from "../hooks";
import { quickPatientSchema } from "../schema";
import type { PatientSummary } from "../types";

interface PatientPickerProps {
  branchId: number;
  selected: PatientSummary | null;
  onSelect: (patient: PatientSummary) => void;
}

/** Inline patient search + quick-create with duplicate-phone choice. */
export function PatientPicker({ branchId, selected, onSelect }: PatientPickerProps) {
  const [query, setQuery] = useState("");
  const [creating, setCreating] = useState(false);
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const [dupInfo, setDupInfo] = useState<{ id: number; name: string } | null>(null);

  const search = usePatientSearch(branchId, query, !creating && !selected);
  const createMut = useCreatePatient(branchId);

  const submitCreate = (allowDuplicate: boolean) => {
    setLocalError(null);
    const parsed = quickPatientSchema.safeParse({ full_name: fullName, phone });
    if (!parsed.success) {
      setLocalError(parsed.error.issues[0]?.message ?? t("unexpectedError"));
      return;
    }
    createMut.mutate(
      {
        branch: branchId,
        full_name: parsed.data.full_name,
        phone: parsed.data.phone,
        allow_duplicate_phone: allowDuplicate,
      },
      {
        onSuccess: (patient) => {
          setDupInfo(null);
          setCreating(false);
          setFullName("");
          setPhone("");
          onSelect(patient);
        },
        onError: (err) => {
          if (err instanceof ApiError && err.code === "duplicate_phone") {
            const exId = Number(err.fieldErrors["existing_patient_id"]?.[0] ?? 0);
            const exName = err.fieldErrors["existing_patient_name"]?.[0] ?? "";
            if (exId > 0) {
              setDupInfo({ id: exId, name: exName });
              return;
            }
          }
          setLocalError(err instanceof Error ? err.message : t("unexpectedError"));
        },
      },
    );
  };

  if (selected) {
    return (
      <div
        className="card"
        style={{
          padding: "10px 12px",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "8px",
          background: "var(--color-primary-soft)",
        }}
      >
        <div>
          <strong>{selected.full_name}</strong>
          <div className="small muted">
            <span className="bidi-ltr">{selected.file_number}</span> ·{" "}
            <span className="bidi-ltr">{selected.phone}</span>
          </div>
        </div>
        <Button size="sm" variant="ghost" onClick={() => onSelect(null as unknown as PatientSummary)}>
          {t("edit")}
        </Button>
      </div>
    );
  }

  if (creating) {
    return (
      <div className="card" style={{ padding: "12px", display: "flex", flexDirection: "column", gap: "10px" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <strong>{t("newPatientToggle")}</strong>
          <Button size="sm" variant="ghost" onClick={() => { setCreating(false); setDupInfo(null); setLocalError(null); }}>
            {t("backToSearch")}
          </Button>
        </div>

        <div className="field">
          <label htmlFor="quick-pat-name">{t("patientNameLabel")}</label>
          <input
            id="quick-pat-name"
            className="input"
            value={fullName}
            onChange={(ev) => setFullName(ev.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="quick-pat-phone">{t("patientPhoneLabel")}</label>
          <input
            id="quick-pat-phone"
            className="input"
            placeholder={t("patientPhonePlaceholder")}
            value={phone}
            onChange={(ev) => { setPhone(ev.target.value); setDupInfo(null); }}
          />
        </div>

        {localError ? <span className="field-error">{localError}</span> : null}

        {dupInfo ? (
          <div className="banner-warning" role="alert">
            <div style={{ marginBlockEnd: "8px" }}>
              {t("duplicatePhoneWarning")} <strong>{dupInfo.name}</strong>
            </div>
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <Button
                size="sm"
                onClick={() =>
                  onSelect({
                    id: dupInfo.id,
                    branch: branchId,
                    branch_code: "",
                    file_number: "",
                    full_name: dupInfo.name,
                    phone,
                    notes: "",
                  })
                }
              >
                {t("useExistingPatient")}
              </Button>
              <Button
                size="sm"
                variant="primary"
                disabled={createMut.isPending}
                onClick={() => submitCreate(true)}
              >
                {t("addAsFamilyMember")}
              </Button>
            </div>
          </div>
        ) : (
          <Button
            variant="primary"
            size="sm"
            disabled={createMut.isPending}
            onClick={() => submitCreate(false)}
          >
            {t("createPatientBtn")}
          </Button>
        )}
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
      <div style={{ display: "flex", gap: "8px" }}>
        <input
          id="patient-search-input"
          className="input"
          placeholder={t("patientSearchPlaceholder")}
          value={query}
          onChange={(ev) => setQuery(ev.target.value)}
        />
        <Button size="sm" onClick={() => setCreating(true)}>
          {t("newPatientToggle")}
        </Button>
      </div>

      {search.isError ? <ErrorBanner error={search.error} onRetry={() => void search.refetch()} /> : null}

      {search.data ? (
        search.data.results.length > 0 ? (
          <div className="search-results">
            {search.data.results.map((p) => (
              <button
                key={p.id}
                type="button"
                className="search-item"
                onClick={() => onSelect(p)}
              >
                <span>{p.full_name}</span>
                <span className="muted bidi-ltr">{p.phone}</span>
              </button>
            ))}
          </div>
        ) : (
          <div className="muted small">{t("noPatientsFound")}</div>
        )
      ) : null}
    </div>
  );
}
