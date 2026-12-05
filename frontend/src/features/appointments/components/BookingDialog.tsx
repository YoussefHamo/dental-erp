import { useState } from "react";

import { t } from "../../../i18n";
import { Field } from "../../patients/components/Field";
import type { PatientRow } from "../../patients/types";
import { useBook } from "../hooks";
import { cairoIso } from "../time";
import type { DoctorColumn } from "../types";
import { bookingError } from "./errors";
import { Dialog } from "./Dialog";
import { PatientPicker } from "./PatientPicker";
import { SlotFields, type SlotValue } from "./SlotFields";

export function BookingDialog({ day, branchId, doctors, durations, initial, onClose }: { day: string; branchId: number; doctors: DoctorColumn[]; durations?: number[]; initial: SlotValue; onClose: () => void }) {
  const [patient, setPatient] = useState<PatientRow | null>(null);
  const [slot, setSlot] = useState(initial);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const book = useBook();
  const submit = () => {
    if (!patient) return setError(t("booking.err.need_patient"));
    setError("");
    book.mutate(
      { patient: patient.id, doctor: slot.doctor, start: cairoIso(day, slot.start), end: cairoIso(day, slot.start + slot.dur), reason },
      { onSuccess: onClose, onError: (e) => setError(bookingError(e)) },
    );
  };
  return (
    <Dialog
      title={t("booking.new")}
      onClose={onClose}
      footer={<>
        <button className="btn btn--glass" type="button" disabled={book.isPending} onClick={submit}>{t("booking.save")}</button>
        <button className="btn btn--secondary" type="button" onClick={onClose}>{t("common.cancel")}</button>
      </>}
    >
      {error && <div className="err-banner" role="alert">{error}</div>}
      <PatientPicker branchId={branchId} value={patient} onChange={setPatient} />
      <SlotFields idp="bk" doctors={doctors} durations={durations} value={slot} onChange={setSlot} />
      <Field id="bk-reason" label={t("booking.reason")}>
        <input id="bk-reason" className="input" maxLength={120} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </Dialog>
  );
}
