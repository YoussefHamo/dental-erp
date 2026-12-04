import { useState } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useDeleteXray, useUploadXray, useXrays, xrayFileUrl } from "../hooks";

/** The codes the server sends for a refused upload, each with its own Arabic line. */
export function uploadErrorText(err: unknown): string {
  if (err instanceof ApiError) {
    const known: Record<string, string> = {
      unsupported_file_type: "patients.xray.err.type",
      unsupported_dicom: "patients.xray.err.dicom",
      file_too_large: "patients.xray.err.size",
      empty_file: "patients.xray.err.empty",
      patient_storage_full: "patients.xray.err.full",
      delete_reason_required: "patients.xray.err.reason",
    };
    const key = known[err.code];
    if (key) return t(key as Parameters<typeof t>[0]);
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("common.generic_error");
}

const kb = (bytes: number) => `${Math.max(1, Math.round(bytes / 1024))} ${t("patients.xray.kb")}`;

export function XrayTab({ patient, canWrite }: { patient: number; canWrite: boolean }) {
  const rows = useXrays(patient);
  const upload = useUploadXray(patient);
  const remove = useDeleteXray(patient);
  const [msg, setMsg] = useState("");
  const [deleting, setDeleting] = useState<number | null>(null);
  const [reason, setReason] = useState("");

  const onPick = (file: File | undefined) => {
    if (!file) return;
    setMsg("");
    const form = new FormData();
    form.append("file", file);
    upload.mutate(form, {
      onError: (err) => setMsg(uploadErrorText(err)),
      onSuccess: () => setMsg(t("patients.xray.saved")),
    });
  };

  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">
          <Icon name="xray" /> {t("patients.tab.xray")}
        </div>
        <div className="spacer" />
        {canWrite && (
          <label className="btn btn--secondary btn--sm">
            <Icon name="clip" />
            <span>{t("patients.xray.upload")}</span>
            <input
              type="file"
              accept="image/jpeg,image/png,application/pdf"
              hidden
              aria-label={t("patients.xray.upload")}
              onChange={(e) => onPick(e.target.files?.[0])}
            />
          </label>
        )}
      </div>
      <p className="caption muted pt-pad">{t("patients.xray.hint")}</p>
      {msg && (
        <p className="pt-pad" role="alert">
          {msg}
        </p>
      )}
      {rows.isPending ? (
        <p className="pt-pad muted">{t("common.loading")}</p>
      ) : rows.isError ? (
        <p className="pt-pad" role="alert">
          {t("patients.xray.load_error")}
        </p>
      ) : rows.data.results.length === 0 ? (
        <p className="pt-pad caption muted">{t("patients.xray.empty")}</p>
      ) : (
        <table className="lines">
          <thead>
            <tr>
              <th>{t("patients.xray.name")}</th>
              <th>{t("patients.xray.date")}</th>
              <th>{t("patients.xray.by")}</th>
              <th>{t("patients.xray.size")}</th>
              <th>{t("patients.xray.delete_col")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.data.results.map((row) => (
              <tr key={row.id}>
                <td>
                  <a href={xrayFileUrl(patient, row.id)} target="_blank" rel="noreferrer">
                    {row.name}
                  </a>
                </td>
                <td className="num">{row.taken_on ?? row.uploaded_at.slice(0, 10)}</td>
                <td>{row.uploaded_by}</td>
                <td className="num">{kb(row.size_bytes)}</td>
                <td>
                  {canWrite && (
                    <button
                      className="icon-btn icon-btn--sm"
                      type="button"
                      aria-label={t("patients.xray.delete")}
                      onClick={() => {
                        setDeleting(row.id);
                        setReason("");
                        setMsg("");
                      }}
                    >
                      <Icon name="x" />
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {deleting !== null && (
        <div className="pt-pad" role="dialog" aria-label={t("patients.xray.delete")}>
          <label className="field__label" htmlFor="xray-reason">
            {t("patients.xray.delete_reason")}
          </label>
          <input
            id="xray-reason"
            className="input"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className="row-actions">
            <button
              className="btn btn--danger btn--sm"
              type="button"
              onClick={() =>
                remove.mutate(
                  { docId: deleting, reason },
                  {
                    onError: (err) => setMsg(uploadErrorText(err)),
                    onSuccess: () => {
                      setDeleting(null);
                      setMsg(t("patients.xray.deleted"));
                    },
                  },
                )
              }
            >
              {t("patients.xray.delete_yes")}
            </button>
            <button
              className="btn btn--ghost btn--sm"
              type="button"
              onClick={() => setDeleting(null)}
            >
              {t("common.cancel")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
