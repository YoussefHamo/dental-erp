import { useState } from "react";

import { Button } from "../../../design-system/Button";
import { ErrorBanner } from "../../../design-system/ErrorBanner";
import { Modal } from "../../../design-system/Modal";
import {
  ALL_STATUSES,
  StatusBadge,
  statusLabel,
  type AppointmentStatusCode,
} from "../../../design-system/StatusBadge";
import { t } from "../../../i18n";
import { formatMinutes12h, isoToCairoMinutes } from "../../../lib/cairo";
import { useChangeStatus, useDeleteAppointment } from "../hooks";
import type { AppointmentItem } from "../types";

interface AppointmentDrawerProps {
  branchId: number;
  date: string;
  appointment: AppointmentItem;
  canBook: boolean;
  canManageStatus: boolean;
  onEdit: () => void;
  onClose: () => void;
}

export function AppointmentDrawer({
  branchId,
  date,
  appointment,
  canBook,
  canManageStatus,
  onEdit,
  onClose,
}: AppointmentDrawerProps) {
  const [confirmDelete, setConfirmDelete] = useState(false);
  const statusMut = useChangeStatus(branchId, date);
  const deleteMut = useDeleteAppointment(branchId, date);
  const error = statusMut.error ?? deleteMut.error;

  const setStatus = (next: AppointmentStatusCode) => {
    statusMut.mutate(
      { id: appointment.id, status: next },
      { onSuccess: () => onClose() },
    );
  };

  return (
    <Modal
      title={t("apptDetailsTitle")}
      onClose={onClose}
      footer={
        <>
          {canBook && !confirmDelete ? (
            <Button variant="danger" onClick={() => setConfirmDelete(true)}>
              {t("delete")}
            </Button>
          ) : null}
          {canBook && confirmDelete ? (
            <Button
              variant="danger"
              disabled={deleteMut.isPending}
              onClick={() => deleteMut.mutate(appointment.id, { onSuccess: onClose })}
            >
              {t("deleteConfirmAction")}
            </Button>
          ) : null}
          {canBook ? <Button onClick={onEdit}>{t("edit")}</Button> : null}
          <Button variant="ghost" onClick={onClose}>
            {t("close")}
          </Button>
        </>
      }
    >
      {error ? <ErrorBanner error={error} /> : null}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "10px" }}>
        <div>
          <strong style={{ fontSize: "16px" }}>{appointment.patient_name}</strong>
          <div className="muted small">
            <span className="bidi-ltr">{appointment.patient_file_number}</span> ·{" "}
            <span className="bidi-ltr">{appointment.patient_phone}</span>
          </div>
        </div>
        <StatusBadge status={appointment.status} />
      </div>

      <div className="card" style={{ padding: "10px 12px", background: "var(--color-surface-subtle)", display: "flex", flexDirection: "column", gap: "4px" }}>
        <div>
          <span className="muted">{t("doctorLabel")}: </span>
          <strong>{appointment.doctor_name}</strong>
        </div>
        {appointment.clinic_name ? (
          <div>
            <span className="muted">{t("clinicLabel")}: </span>
            <strong>{appointment.clinic_name}</strong>
          </div>
        ) : null}
        <div>
          <span className="muted">{t("startTimeLabel")}: </span>
          <strong>
            {formatMinutes12h(isoToCairoMinutes(appointment.starts_at))} ·{" "}
            {appointment.duration_minutes} {t("minutesUnit")}
          </strong>
        </div>
        {appointment.notes ? (
          <div>
            <span className="muted">{t("notesLabel")}: </span>
            <span>{appointment.notes}</span>
          </div>
        ) : null}
      </div>

      {canManageStatus ? (
        <div className="field">
          <span style={{ fontSize: "13px", fontWeight: 600 }}>{t("changeStatusTitle")}</span>
          <div className="status-grid">
            {ALL_STATUSES.map((st) => (
              <Button
                key={st}
                size="sm"
                variant={appointment.status === st ? "primary" : "secondary"}
                disabled={statusMut.isPending}
                onClick={() => setStatus(st)}
              >
                {statusLabel(st)}
              </Button>
            ))}
          </div>
        </div>
      ) : null}

      {confirmDelete ? <div className="banner-warning">{t("deleteConfirmTitle")}</div> : null}
    </Modal>
  );
}
