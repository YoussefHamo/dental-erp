import { useEffect, useState } from "react";

import { t } from "../../../i18n";
import { Field } from "../../patients/components/Field";
import { usePatientSearch } from "../../patients/hooks";
import type { PatientRow } from "../../patients/types";
import { formatPhone } from "../../patients/validation";

export function PatientPicker({ branchId, value, onChange }: { branchId: number; value: PatientRow | null; onChange: (p: PatientRow) => void }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const id = window.setTimeout(() => setQ(text.trim()), 200);
    return () => window.clearTimeout(id);
  }, [text]);
  const query = usePatientSearch(q);
  const rows = q.length >= 2 ? (query.data?.pages.flatMap((p) => p.results) ?? []).filter((p) => p.branch.id === branchId) : [];
  return (
    <Field id="pp-q" label={t("booking.patient")} required>
      <input id="pp-q" className="input" type="search" autoComplete="off" placeholder={t("booking.patient_search")} value={text} onChange={(e) => setText(e.target.value)} />
      {value && <span className="pill pill--confirmed" role="status">{value.full_name} · <span className="num">{value.file_number}</span></span>}
      {q.length >= 2 && !value && (
        <ul className="pick" aria-label={t("booking.patient_results")}>
          {rows.length === 0 && !query.isPending && <li className="pt-hint">{t("booking.patient_none")}</li>}
          {rows.map((p) => (
            <li key={p.id}>
              <button type="button" className="pick__item" aria-pressed={value !== null && (value as PatientRow).id === p.id} onClick={() => onChange(p)}>
                <span>{p.full_name}</span>
                <span className="caption muted num">{p.file_number} · {formatPhone(p.phone)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Field>
  );
}
