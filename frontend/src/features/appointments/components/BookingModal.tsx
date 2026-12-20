import { useState } from "react";

import { Button } from "../../../design-system/Button";
import { ErrorBanner } from "../../../design-system/ErrorBanner";
import { Modal } from "../../../design-system/Modal";
import { t } from "../../../i18n";
import { buildDaySlots, cairoSlotToIso, timeStringToMinutes } from "../../../lib/cairo";
import {
  useCreateAppointment,
  usePromoteWaitlist,
  useUpdateAppointment,
} from "../hooks";
import {
  ALLOWED_DURATIONS,
  type AppointmentItem,
  type DaySchedule,
  type PatientSummary,
  type WaitlistItem,
} from "../types";
import { PatientPicker } from "./PatientPicker";

interface BookingModalProps {
  branchId: number;
  schedule: DaySchedule;
  initialDoctorId?: number | null;
  initialClinicId?: number | null;
  initialMinutes?: number;
  editing?: AppointmentItem | null;
  promoting?: WaitlistItem | null;
  onClose: () => void;
}

export function BookingModal({
  branchId,
  schedule,
  initialDoctorId = null,
  initialClinicId = null,
  initialMinutes,
  editing = null,
  promoting = null,
  onClose,
}: BookingModalProps) {
  const defaultPatient: PatientSummary | null = editing
    ? {
        id: editing.patient,
        branch: branchId,
        branch_code: schedule.branch.code,
        file_number: editing.patient_file_number,
        full_name: editing.patient_name,
        phone: editing.patient_phone,
        notes: "",
      }
    : promoting
      ? {
          id: promoting.patient,
          branch: branchId,
          branch_code: schedule.branch.code,
          file_number: promoting.patient_file_number,
          full_name: promoting.patient_name,
          phone: promoting.patient_phone,
          notes: "",
        }
      : null;

  const bh = schedule.branch_hours;
  const openMin = bh?.open_time ? timeStringToMinutes(bh.open_time, false) : 0;
  const closeMin = bh?.close_time ? timeStringToMinutes(bh.close_time, true) : 1440;
  const slots = buildDaySlots(openMin, closeMin, schedule.date);

  const [patient, setPatient] = useState<PatientSummary | null>(defaultPatient);
  const [doctorId, setDoctorId] = useState<number>(
    editing?.doctor ?? promoting?.doctor ?? initialDoctorId ?? schedule.doctors[0]?.id ?? 0,
  );
  const [clinicId, setClinicId] = useState<number | null>(
    editing?.clinic ?? initialClinicId ?? null,
  );
  const [startMin, setStartMin] = useState<number>(
    initialMinutes ?? slots[0]?.minutes ?? 600,
  );
  const [duration, setDuration] = useState<number>(
    editing?.duration_minutes ?? promoting?.duration_minutes ?? 30,
  );
  const [notes, setNotes] = useState<string>(editing?.notes ?? promoting?.notes ?? "");
  const [error, setError] = useState<unknown>(null);

  const createMut = useCreateAppointment(branchId, schedule.date);
  const updateMut = useUpdateAppointment(branchId, schedule.date);
  const promoteMut = usePromoteWaitlist(branchId, schedule.date);
  const isPending = createMut.isPending || updateMut.isPending || promoteMut.isPending;

  const title = editing
    ? t("editModalTitle")
    : promoting
      ? t("waitlistPromoteTitle")
      : t("bookModalTitle");

  const handleSubmit = () => {
    setError(null);
    if (!patient && !editing && !promoting) {
      setError(new Error(t("requiredField")));
      return;
    }
    if (!doctorId) {
      setError(new Error(t("requiredField")));
      return;
    }
    const iso = cairoSlotToIso(schedule.date, startMin);
    if (!iso) {
      setError(new Error(t("unexpectedError")));
      return;
    }

    if (editing) {
      updateMut.mutate(
        {
          id: editing.id,
          payload: {
            doctor: doctorId,
            clinic: clinicId,
            starts_at: iso,
            duration_minutes: duration,
            notes,
          },
        },
        { onSuccess: onClose, onError: (err) => setError(err) },
      );
      return;
    }

    if (promoting) {
      promoteMut.mutate(
        {
          id: promoting.id,
          payload: {
            doctor: doctorId,
            clinic: clinicId,
            starts_at: iso,
            duration_minutes: duration,
          },
        },
        { onSuccess: onClose, onError: (err) => setError(err) },
      );
      return;
    }

    if (!patient) return;
    createMut.mutate(
      {
        branch: branchId,
        patient: patient.id,
        doctor: doctorId,
        clinic: clinicId,
        starts_at: iso,
        duration_minutes: duration,
        notes,
      },
      { onSuccess: onClose, onError: (err) => setError(err) },
    );
  };

  return (
    <Modal
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t("cancel")}
          </Button>
          <Button variant="primary" disabled={isPending} onClick={handleSubmit}>
            {editing ? t("saveChanges") : t("confirmBook")}
          </Button>
        </>
      }
    >
      {error ? <ErrorBanner error={error} /> : null}

      <div className="field">
        <label htmlFor="patient-search-input">{t("patientLabel")}</label>
        {editing || promoting ? (
          <div className="card" style={{ padding: "8px 12px", background: "var(--color-surface-subtle)" }}>
            <strong>{patient?.full_name}</strong>{" "}
            <span className="muted bidi-ltr">{patient?.phone}</span>
          </div>
        ) : (
          <PatientPicker
            branchId={branchId}
            selected={patient}
            onSelect={(p) => setPatient(p && p.id ? p : null)}
          />
        )}
      </div>

      <div className="form-row-2">
        <div className="field">
          <label htmlFor="book-doctor">{t("doctorLabel")}</label>
          <select
            id="book-doctor"
            className="select"
            value={doctorId}
            onChange={(ev) => setDoctorId(Number(ev.target.value))}
          >
            {schedule.doctors.map((d) => (
              <option key={d.id} value={d.id}>
                {d.full_name}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="book-clinic">{t("clinicLabel")}</label>
          <select
            id="book-clinic"
            className="select"
            value={clinicId ?? ""}
            onChange={(ev) => setClinicId(ev.target.value ? Number(ev.target.value) : null)}
          >
            <option value="">{t("noClinicOption")}</option>
            {schedule.clinics.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="field">
        <label htmlFor="book-time">{t("startTimeLabel")}</label>
        <select
          id="book-time"
          className="select"
          value={startMin}
          onChange={(ev) => setStartMin(Number(ev.target.value))}
        >
          {slots.map((s) => (
            <option key={s.iso} value={s.minutes}>
              {s.label}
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
        <label htmlFor="book-notes">{t("notesLabel")}</label>
        <textarea
          id="book-notes"
          className="textarea"
          rows={2}
          value={notes}
          onChange={(ev) => setNotes(ev.target.value)}
        />
      </div>
    </Modal>
  );
}
