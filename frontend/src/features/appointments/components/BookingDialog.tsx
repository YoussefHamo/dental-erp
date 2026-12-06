import { useEffect, useRef, useState } from "react";

import { t } from "../../../i18n";
import { Field } from "../../patients/components/Field";
import type { PatientRow } from "../../patients/types";
import { ApiError } from "../../../lib/http";
import { useBook } from "../hooks";
import { cairoSpan, WHOLE_DAY, type DayWindow } from "../time";
import type { Appointment, BookingSource, DoctorColumn } from "../types";
import { bookingError } from "./errors";
import { Dialog } from "./Dialog";
import { PatientPicker } from "./PatientPicker";
import { daySlots } from "../time";
import { SlotFields, type SlotValue } from "./SlotFields";

export function BookingDialog({ day, branchId, doctors, durations, initial, initialPatient = null, source, window: win, appointments = [], onBooked, onClose }: { day: string; branchId: number; doctors: DoctorColumn[]; durations?: number[]; initial: SlotValue; initialPatient?: PatientRow | null; source?: BookingSource; window?: DayWindow; appointments?: Appointment[]; onBooked?: (a: Appointment) => void; onClose: () => void }) {
  const [patient, setPatient] = useState<PatientRow | null>(initialPatient);
  const [slot, setSlot] = useState(initial);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const errRef = useRef<HTMLDivElement | null>(null);
  // The reason a save was refused sits next to the button that was pressed, so it is on screen in
  // the window the person is actually using (Youssef's own 1280x720 hid it inside the scrolled
  // body, 6 Dec). Scrolling it into view is the belt to that brace.
  useEffect(() => {
    if (!error) return;
    errRef.current?.scrollIntoView({ block: "nearest" });
    // A screen reader user is told the save failed; the focus goes with the words, or they keep
    // reading a form that looks like it is still waiting to be filled (Main, 6 Dec).
    errRef.current?.focus();
  }, [error]);
  const book = useBook();
  const submit = () => {
    if (!patient) return setError(t("booking.err.need_patient"));
    if (slot.start === null) return setError(t("booking.err.need_time"));
    // The list already refuses a taken time; this is the same check at the moment of saving, so a
    // value left in state can never be submitted.
    const free = daySlots(day, slot.doctor, doctors.find((d) => d.id === slot.doctor)?.hours ?? null, win ?? WHOLE_DAY, appointments, slot.dur).some((s) => s.start === slot.start && !s.taken);
    if (!free) return setError(t("booking.err.slot_taken"));
    setError("");
    const span = cairoSpan(day, slot.start, slot.dur);
    book.mutate(
      // The source is the only trace a CRM booking leaves: the visit itself is an ordinary visit.
      { patient: patient.id, doctor: slot.doctor, start: span.start, end: span.end, reason, ...(source ? { source } : {}) },
      {
        onSuccess: (made) => { onBooked?.(made); onClose(); },
        onError: (e) => {
          setError(bookingError(e));
          // Someone took this time between the list loading and the save. Clear the pick: pressing
          // save again must not book a time she never chose.
          if (e instanceof ApiError && e.code === "slot_taken") setSlot((s) => ({ ...s, start: null }));
        },
      },
    );
  };
  return (
    <Dialog
      title={t("booking.new")}
      onClose={onClose}
      footer={
        <div className="dlg-foot-stack">
          {error && <div className="err-banner" role="alert" tabIndex={-1} ref={errRef}>{error}</div>}
          <div className="dlg-foot-stack__actions">
            <button className="btn btn--glass" type="button" disabled={book.isPending || slot.start === null} onClick={submit}>{t("booking.save")}</button>
            <button className="btn btn--secondary" type="button" onClick={onClose}>{t("common.cancel")}</button>
          </div>
        </div>
      }
    >
      <PatientPicker branchId={branchId} value={patient} onChange={setPatient} />
      <SlotFields day={day} idp="bk" doctors={doctors} durations={durations} value={slot} onChange={(v) => { setSlot(v); if (v.start !== null) setError(""); }} window={win} appointments={appointments} />
      <Field id="bk-reason" label={t("booking.reason")}>
        <input id="bk-reason" className="input" maxLength={120} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </Dialog>
  );
}
