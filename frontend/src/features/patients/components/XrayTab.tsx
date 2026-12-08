import { useState } from "react";

import { Icon } from "../../../design-system/Icon";
import { t, type MessageKey } from "../../../i18n";
import { shortDate } from "../../../lib/format";
import { ar } from "../../../i18n/ar";
import { ApiError } from "../../../lib/http";
import { useDeleteXray, useUploadXray, useXrays, xrayFileUrl, xrayOriginalUrl } from "../hooks";

/** The codes the server sends for a refused upload, each with its own Arabic line. */
export function uploadErrorText(err: unknown): string {
  if (err instanceof ApiError) {
    const known: Record<string, string> = {
      unsupported_file_type: "patients.xray.err.type",
      dicom_compressed_unsupported: "patients.xray.err.dicom_compressed",
      dicom_unreadable: "patients.xray.err.dicom_unreadable",
      dicom_no_pixel_data: "patients.xray.err.dicom_no_image",
      dicom_image_too_large: "patients.xray.err.dicom_big",
      dicom_unsupported_photometric: "patients.xray.err.dicom_colour",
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

/** The Arabic word for a code from the machine, or the code itself when we have no word for it. */
function label(prefix: string, code: string): string {
  const key = `${prefix}.${code}`;
  return key in ar ? ar[key as MessageKey] : code;
}

const kb = (bytes: number) => `${Math.max(1, Math.round(bytes / 1024))} ${t("patients.xray.kb")}`;

export function XrayTab({ patient, canWrite }: { patient: number; canWrite: boolean }) {
  const rows = useXrays(patient);
  const upload = useUploadXray(patient);
  const remove = useDeleteXray(patient);
  const [msg, setMsg] = useState("");
  const [deleting, setDeleting] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [previewing, setPreviewing] = useState<number | null>(null);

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
              accept="image/jpeg,image/png,application/pdf,application/dicom,.dcm"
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
        <table className="lines lines--xray">
          <thead>
            <tr>
              <th>{t("patients.xray.name")}</th>
              <th>{t("patients.xray.details")}</th>
              <th>{t("patients.xray.date")}</th>
              <th>{t("patients.xray.by")}</th>
              <th>{t("patients.xray.size")}</th>
              <th>{t("patients.xray.delete_col")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.data.results.map((row) => (
              <tr key={row.id}>
                <td className="lines__name">
                  <a href={xrayFileUrl(patient, row.id)} target="_blank" rel="noreferrer">
                    {row.name}
                  </a>
                  {row.kind && row.kind !== "imaging" ? (
                    <span className="muted"> · {label("patients.xray.kind", row.kind)}</span>
                  ) : null}
                </td>
                <td>
                  {row.file_kind === "dicom" && row.dicom ? (
                    <div data-testid="dicom-details">
                      <div>
                        {label("patients.xray.modality", row.dicom.modality) || "DICOM"}
                        {row.dicom.body_part
                          ? ` · ${label("patients.xray.body", row.dicom.body_part)}`
                          : ""}
                      </div>
                      {row.dicom.study_date && (
                        <div className="caption muted">
                          {t("patients.xray.study_date")}:{" "}
                          <span className="num">{row.dicom.study_date}</span>
                        </div>
                      )}
                      {row.dicom.device && (
                        <div className="caption muted">
                          {t("patients.xray.device")}: <bdi dir="ltr">{row.dicom.device}</bdi>
                        </div>
                      )}
                      {row.dicom.number_of_frames > 1 && (
                        <div className="caption" data-testid="dicom-frames">
                          {t("patients.xray.frames")}:{" "}
                          <span className="num">{row.dicom.number_of_frames}</span>
                          {" · "}
                          {t("patients.xray.frames_note")}
                        </div>
                      )}
                      <div className="row-actions">
                        <button
                          className="btn btn--ghost btn--sm"
                          type="button"
                          onClick={() => setPreviewing(previewing === row.id ? null : row.id)}
                        >
                          {previewing === row.id
                            ? t("patients.xray.preview_hide")
                            : t("patients.xray.preview")}
                        </button>
                        <a
                          className="btn btn--ghost btn--sm"
                          href={xrayOriginalUrl(patient, row.id)}
                        >
                          {t("patients.xray.original")}
                        </a>
                      </div>
                    </div>
                  ) : (
                    "—"
                  )}
                </td>
                <td>
                  <span className="date">{shortDate((row.taken_on ?? row.uploaded_at).slice(0, 10))}</span>
                </td>
                <td>{row.uploaded_by}</td>
                <td>
                  <span className="num">{kb(row.size_bytes)}</span>
                </td>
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
      {previewing !== null && (
        <div className="pt-pad" data-testid="dicom-preview">
          <p className="caption muted">
            {rows.data?.results.find((r) => r.id === previewing)?.name}
          </p>
          <img
            src={xrayFileUrl(patient, previewing)}
            alt={t("patients.xray.preview")}
            style={{ maxWidth: "100%", maxHeight: 520, background: "#000" }}
          />
        </div>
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
