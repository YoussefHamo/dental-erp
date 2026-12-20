import { useState } from "react";

import { Button } from "../../../design-system/Button";
import { ErrorBanner } from "../../../design-system/ErrorBanner";
import { Modal } from "../../../design-system/Modal";
import { t } from "../../../i18n";
import { useAddWaitlist } from "../hooks";
import { ALLOWED_DURATIONS, type DaySchedule, type PatientSummary } from "../types";
import { PatientPicker } from "./PatientPicker";

interface WaitlistModalProps {
  branchId: number;
  schedule: DaySchedule;
  onClose: () => void;
}

export function WaitlistModal({ branchId, schedule, onClose }: WaitlistModalProps) {
  const [patient, setPatient] = useState<PatientSummary | null>(null);
  const [doctorId, setDoctorId] = useState<number | null>(null);
  const [duration, setDuration] = useState<number>(30);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<unknown>(null);

  const addMut = useAddWaitlist(branchId, schedule.date);

  const handleSubmit = () => {
    setError(null);
    if (!patient) {
      setError(new Error(t("requiredField")));
      return;
    }
    addMut.mutate(
      {
        branch: branchId,
        patient: patient.id,
        doctor: doctorId,
        wait_date: schedule.date,
        duration_minutes: duration,
        notes,
      },
      { onSuccess: onClose, onError: (err) => setError(err) },
    );
  };

  return (
    <Modal
      title={t("waitlistModalTitle")}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t("cancel")}
          </Button>
          <Button variant="primary" disabled={addMut.isPending} onClick={handleSubmit}>
            {t("waitlistAddBtn")}
          </Button>
        </>
      }
    >
      {error ? <ErrorBanner error={error} /> : null}
      <div className="field">
        <label htmlFor="patient-search-input">{t("patientLabel")}</label>
        <PatientPicker
          branchId={branchId}
          selected={patient}
          onSelect={(p) => setPatient(p && p.id ? p : null)}
        />
      </div>

      <div className="field">
        <label htmlFor="wl-doctor">{t("doctorLabel")}</label>
        <select
          id="wl-doctor"
          className="select"
          value={doctorId ?? ""}
          onChange={(ev) => setDoctorId(ev.target.value ? Number(ev.target.value) : null)}
        >
          <option value="">{t("waitlistAnyDoctor")}</option>
          {schedule.doctors.map((d) => (
            <option key={d.id} value={d.id}>
              {d.full_name}
            </option>
          ))}
        </select>
      </div>

      <div className="field">
        <span style={{ fontSize: "13px", fontWeight: 500 }}>{t("durationLabel")}</span>
        <div className="duration-pills">
          {ALLOWED_DURATIONS.map((d) => (
            <button
              key={d}
              type="button"
              className="pill-btn"
              aria-pressed={duration === d}
              onClick={() => setDuration(d)}
            >
              {d} {t("minutesUnit")}
            </button>
          ))}
        </div>
      </div>

      <div className="field">
        <label htmlFor="wl-notes">{t("notesLabel")}</label>
        <textarea
          id="wl-notes"
          className="textarea"
          rows={2}
          value={notes}
          onChange={(ev) => setNotes(ev.target.value)}
        />
      </div>
    </Modal>
  );
}
