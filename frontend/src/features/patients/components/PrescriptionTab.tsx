import { shortDate } from "../../../lib/format";
import { DateField } from "../../../design-system/DateField";
import { useState } from "react";
import { createPortal } from "react-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import type { DrugRow, PrescriptionRow } from "../clinicalTypes";
import { A4_SHEET, printSurface } from "../../../lib/print";
import { useCreatePrescription, usePrescriptions } from "../hooks";

const EMPTY: DrugRow = { name: "", dose: "", frequency: "", duration: "", instructions: "" };

function rxError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === "drug_required") return t("patients.rx.err.drug");
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("common.generic_error");
}

/** A4, Arabic, clinic header, one prescription per page (spec 04: الطباعة A4). */
export function PrintSheet({ row }: { row: PrescriptionRow }) {
  return (
    <div id="rx-print" className="print-sheet" role="document" aria-label={t("print.clinic")}>
      <header className="print-sheet__head">
        <div>
          <div className="print-sheet__clinic">{t("print.clinic")}</div>
          <div className="print-sheet__sub">{t("print.clinic_sub")}</div>
        </div>
        <div className="print-sheet__logo">{t("print.clinic_mark")}</div>
      </header>
      <div className="print-sheet__meta">
        <span>
          {t("patients.rx.patient")}: {row.patient_name}
        </span>
        <span>
          {t("patients.rx.file")}: {row.file_number}
        </span>
        <span>
          {t("patients.rx.date")}: {shortDate(row.issued_on)}
        </span>
      </div>
      <h2 className="print-sheet__title">{t("print.rx_title")}</h2>
      <table className="print-sheet__table">
        <thead>
          <tr>
            <th>{t("patients.rx.drug")}</th>
            <th>{t("patients.rx.dose")}</th>
            <th>{t("patients.rx.frequency")}</th>
            <th>{t("patients.rx.duration")}</th>
            <th>{t("patients.rx.instructions")}</th>
          </tr>
        </thead>
        <tbody>
          {row.drugs.map((d, i) => (
            <tr key={`${d.name}-${i}`}>
              <td>{d.name}</td>
              <td>{d.dose}</td>
              <td>{d.frequency}</td>
              <td>{d.duration}</td>
              <td>{d.instructions}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {row.notes && (
        <p className="print-sheet__notes">
          <strong>{t("print.notes")}</strong> {row.notes}
        </p>
      )}
      <footer className="print-sheet__foot">
        <span>
          {t("patients.rx.doctor")}: {row.doctor}
        </span>
        <span className="print-sheet__sign">{t("print.signature")}</span>
      </footer>
    </div>
  );
}

export function PrescriptionTab({ patient, canWrite }: { patient: number; canWrite: boolean }) {
  const rows = usePrescriptions(patient);
  const create = useCreatePrescription(patient);
  const [open, setOpen] = useState(false);
  const [issuedOn, setIssuedOn] = useState(new Date().toISOString().slice(0, 10));
  const [notes, setNotes] = useState("");
  const [drugs, setDrugs] = useState<DrugRow[]>([{ ...EMPTY }]);
  const [msg, setMsg] = useState("");
  const [printing, setPrinting] = useState<PrescriptionRow | null>(null);

  const setDrug = (index: number, key: keyof DrugRow, value: string) =>
    setDrugs((list) => list.map((d, i) => (i === index ? { ...d, [key]: value } : d)));

  const print = (row: PrescriptionRow) => {
    setPrinting(row);
    // The sheet has to be mounted before the print snapshot, and it brings its own paper.
    window.setTimeout(() => printSurface(A4_SHEET), 60);
  };

  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">
          <Icon name="pill" /> {t("patients.tab.rx")}
        </div>
        <div className="spacer" />
        {canWrite && (
          <button className="btn btn--secondary btn--sm" type="button" onClick={() => setOpen(!open)}>
            <Icon name="plus" />
            <span>{t("patients.rx.new")}</span>
          </button>
        )}
      </div>
      {msg && (
        <p className="pt-pad" role="alert">
          {msg}
        </p>
      )}
      {rows.isPending ? (
        <p className="pt-pad muted">{t("common.loading")}</p>
      ) : rows.isError ? (
        <p className="pt-pad" role="alert">
          {t("patients.rx.load_error")}
        </p>
      ) : rows.data.results.length === 0 ? (
        <p className="pt-pad caption muted">{t("patients.rx.empty")}</p>
      ) : (
        rows.data.results.map((row) => (
          <div key={row.id} className="rx-block">
            <div className="rx-block__head">
              <span className="num">{row.issued_on}</span>
              <span className="muted">{row.doctor}</span>
              <div className="spacer" />
              <button
                className="btn btn--ghost btn--sm"
                type="button"
                onClick={() => print(row)}
              >
                <Icon name="printer" />
                <span>{t("patients.rx.print")}</span>
              </button>
            </div>
            <table className="lines">
              <thead>
                <tr>
                  <th>{t("patients.rx.drug")}</th>
                  <th>{t("patients.rx.dose")}</th>
                  <th>{t("patients.rx.frequency")}</th>
                  <th>{t("patients.rx.duration")}</th>
                  <th>{t("patients.rx.instructions")}</th>
                </tr>
              </thead>
              <tbody>
                {row.drugs.map((d, i) => (
                  <tr key={`${row.id}-${i}`}>
                    <td>{d.name}</td>
                    <td>{d.dose || "—"}</td>
                    <td>{d.frequency || "—"}</td>
                    <td>{d.duration || "—"}</td>
                    <td>{d.instructions || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {row.notes && <p className="caption muted pt-pad">{row.notes}</p>}
          </div>
        ))
      )}

      {open && (
        <div className="pt-pad" role="dialog" aria-label={t("patients.rx.new")}>
          <label className="field__label" htmlFor="rx-date">
            {t("patients.rx.date")}
          </label>
          <DateField
            id="rx-date"
            label={t("patients.rx.date")}
            value={issuedOn}
            onChange={setIssuedOn}
          />
          {drugs.map((d, i) => (
            <div key={i} className="rx-drug">
              <input
                className="input"
                aria-label={t("patients.rx.drug")}
                placeholder={t("patients.rx.drug")}
                value={d.name}
                onChange={(e) => setDrug(i, "name", e.target.value)}
              />
              <input
                className="input"
                aria-label={t("patients.rx.dose")}
                placeholder={t("patients.rx.dose")}
                value={d.dose}
                onChange={(e) => setDrug(i, "dose", e.target.value)}
              />
              <input
                className="input"
                aria-label={t("patients.rx.frequency")}
                placeholder={t("patients.rx.frequency")}
                value={d.frequency}
                onChange={(e) => setDrug(i, "frequency", e.target.value)}
              />
              <input
                className="input"
                aria-label={t("patients.rx.duration")}
                placeholder={t("patients.rx.duration")}
                value={d.duration}
                onChange={(e) => setDrug(i, "duration", e.target.value)}
              />
            </div>
          ))}
          <button
            className="btn btn--ghost btn--sm"
            type="button"
            onClick={() => setDrugs((list) => [...list, { ...EMPTY }])}
          >
            {t("patients.rx.add_drug")}
          </button>
          <label className="field__label" htmlFor="rx-notes">
            {t("patients.rx.notes")}
          </label>
          <input
            id="rx-notes"
            className="input"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          <div className="row-actions">
            <button
              className="btn btn--primary btn--sm"
              type="button"
              onClick={() =>
                create.mutate(
                  { issued_on: issuedOn, notes, drugs },
                  {
                    onError: (err) => setMsg(rxError(err)),
                    onSuccess: () => {
                      setOpen(false);
                      setDrugs([{ ...EMPTY }]);
                      setNotes("");
                      setMsg(t("patients.rx.saved"));
                    },
                  },
                )
              }
            >
              {t("patients.rx.save")}
            </button>
            <button className="btn btn--ghost btn--sm" type="button" onClick={() => setOpen(false)}>
              {t("common.cancel")}
            </button>
          </div>
        </div>
      )}
      {printing && createPortal(<PrintSheet row={printing} />, document.body)}
    </div>
  );
}
