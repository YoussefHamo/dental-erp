import { DateField } from "../../../design-system/DateField";
import { useState } from "react";
import { createPortal } from "react-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { A4_SHEET, printSurface } from "../../../lib/print";
import { shortDate } from "../../../lib/format";
import type { ConsentRow } from "../clinicalTypes";
import { useConsents, useCreateConsent } from "../hooks";

function consentError(err: unknown): string {
  if (err instanceof ApiError) {
    const known: Record<string, string> = {
      unsupported_file_type: "patients.xray.err.type",
      file_too_large: "patients.xray.err.size",
      empty_file: "patients.xray.err.empty",
      procedure_required: "patients.consent.err.procedure",
      consent_text_required: "patients.consent.err.text",
    };
    const key = known[err.code];
    if (key) return t(key as Parameters<typeof t>[0]);
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("common.generic_error");
}

function ConsentPrint({ row }: { row: ConsentRow }) {
  return (
    <div id="consent-print" className="print-sheet" role="document" aria-label={t("print.clinic")}>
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
          {t("patients.rx.file")}: <span className="num ltr">{row.file_number}</span>
        </span>
      </div>
      <h2 className="print-sheet__title">{t("print.consent_title")}</h2>
      <p className="print-sheet__notes">{row.procedure}</p>
      <p className="print-sheet__body">{row.text_agreed}</p>
      <div className="print-sheet__meta">
        <span>
          {t("patients.consent.signed_on")}: <span className="date">{shortDate(row.signed_on)}</span>
        </span>
        <span>
          {t("patients.consent.taken_by")}: {row.taken_by}
        </span>
        <span>
          {t("patients.consent.version")}: {row.version}
        </span>
      </div>
      <footer className="print-sheet__foot">
        <span className="print-sheet__sign">
          {row.signature_url && (
            <img className="print-sheet__sig" src={row.signature_url} alt="" />
          )}
          <span className="print-sheet__sig-label">{t("patients.consent.signature")}</span>
        </span>
      </footer>
    </div>
  );
}

export function ConsentTab({ patient, canWrite }: { patient: number; canWrite: boolean }) {
  const rows = useConsents(patient);
  const create = useCreateConsent(patient);
  const [open, setOpen] = useState(false);
  const [procedure, setProcedure] = useState("");
  const [text, setText] = useState("");
  const [signedOn, setSignedOn] = useState(new Date().toISOString().slice(0, 10));
  const [file, setFile] = useState<File | null>(null);
  const [msg, setMsg] = useState("");
  const [printing, setPrinting] = useState<ConsentRow | null>(null);

  const print = (row: ConsentRow) => {
    setPrinting(row);
    window.setTimeout(() => printSurface(A4_SHEET), 60);
  };

  const save = () => {
    const form = new FormData();
    form.append("procedure", procedure);
    form.append("text_agreed", text);
    form.append("signed_on", signedOn);
    if (file) form.append("signature", file);
    else form.append("signature", new Blob([]), "");
    create.mutate(form, {
      onError: (err) => setMsg(consentError(err)),
      onSuccess: () => {
        setOpen(false);
        setProcedure("");
        setText("");
        setFile(null);
        setMsg(t("patients.consent.saved"));
      },
    });
  };

  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">
          <Icon name="shield" /> {t("patients.tab.consent")}
        </div>
        <div className="spacer" />
        {canWrite && (
          <button className="btn btn--secondary btn--sm" type="button" onClick={() => setOpen(!open)}>
            <Icon name="plus" />
            <span>{t("patients.consent.new")}</span>
          </button>
        )}
      </div>
      <p className="caption muted pt-pad">{t("patients.consent.hint")}</p>
      {msg && (
        <p className="pt-pad" role="alert">
          {msg}
        </p>
      )}
      {rows.isPending ? (
        <p className="pt-pad muted">{t("common.loading")}</p>
      ) : rows.isError ? (
        <p className="pt-pad" role="alert">
          {t("patients.consent.load_error")}
        </p>
      ) : rows.data.results.length === 0 ? (
        <p className="pt-pad caption muted">{t("patients.consent.empty")}</p>
      ) : (
        <table className="lines">
          <thead>
            <tr>
              <th>{t("patients.consent.procedure")}</th>
              <th>{t("patients.consent.signed_on")}</th>
              <th>{t("patients.consent.taken_by")}</th>
              <th>{t("patients.consent.version")}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.data.results.map((row) => (
              <tr key={row.id}>
                <td>{row.procedure}</td>
                <td className="num">{row.signed_on}</td>
                <td>{row.taken_by}</td>
                <td className="num">{row.version}</td>
                <td>
                  <button className="btn btn--ghost btn--sm" type="button" onClick={() => print(row)}>
                    <Icon name="printer" />
                    <span>{t("patients.consent.print")}</span>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {open && (
        <div className="pt-pad" role="dialog" aria-label={t("patients.consent.new")}>
          <label className="field__label" htmlFor="consent-procedure">
            {t("patients.consent.procedure")}
          </label>
          <input
            id="consent-procedure"
            className="input"
            value={procedure}
            onChange={(e) => setProcedure(e.target.value)}
          />
          <label className="field__label" htmlFor="consent-text">
            {t("patients.consent.text")}
          </label>
          <textarea
            id="consent-text"
            className="input"
            rows={4}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <label className="field__label" htmlFor="consent-date">
            {t("patients.consent.signed_on")}
          </label>
          <DateField
            id="consent-date"
            label={t("patients.consent.signed_on")}
            value={signedOn}
            onChange={setSignedOn}
          />
          <label className="field__label" htmlFor="consent-signature">
            {t("patients.consent.signature")}
          </label>
          <input
            id="consent-signature"
            className="input"
            type="file"
            accept="image/jpeg,image/png"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <div className="row-actions">
            <button className="btn btn--primary btn--sm" type="button" onClick={save}>
              {t("patients.consent.save")}
            </button>
            <button className="btn btn--ghost btn--sm" type="button" onClick={() => setOpen(false)}>
              {t("common.cancel")}
            </button>
          </div>
        </div>
      )}
      {printing && createPortal(<ConsentPrint row={printing} />, document.body)}
    </div>
  );
}
