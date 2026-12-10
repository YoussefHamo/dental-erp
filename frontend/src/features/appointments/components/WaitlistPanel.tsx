import { useState } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { minutesText } from "../../../lib/plural";
import { Field } from "../../patients/components/Field";
import type { PatientRow } from "../../patients/types";
import { formatPhone } from "../../patients/validation";
import { useAddWaiting, usePromote, useRemoveWaiting } from "../hooks";
import { clockFromIso } from "../../../lib/clock";
import { cairoSpan, WHOLE_DAY, type DayWindow } from "../time";
import type { Appointment, DoctorColumn, WaitEntry } from "../types";
import { bookingError } from "./errors";
import { Dialog } from "./Dialog";
import { PatientPicker } from "./PatientPicker";
import { SlotFields, type SlotValue } from "./SlotFields";

function minutesSince(iso: string, now: Date) {
  return Math.max(0, Math.round((now.getTime() - new Date(iso).getTime()) / 60000));
}

function AddDialog({ day, branchId, onClose }: { day: string; branchId: number; onClose: () => void }) {
  const [patient, setPatient] = useState<PatientRow | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const add = useAddWaiting();
  const submit = () => {
    if (!patient) return setError(t("booking.err.need_patient"));
    add.mutate({ patient: patient.id, date: day, note }, { onSuccess: onClose, onError: (e) => setError(bookingError(e)) });
  };
  return (
    <Dialog title={t("waitlist.add")} onClose={onClose}
      footer={<>
        <button className="btn btn--glass" type="button" disabled={add.isPending} onClick={submit}>{t("waitlist.add_save")}</button>
        <button className="btn btn--secondary" type="button" onClick={onClose}>{t("common.cancel")}</button>
      </>}>
      {error && <div className="err-banner" role="alert">{error}</div>}
      <PatientPicker branchId={branchId} value={patient} onChange={setPatient} />
      <Field id="wl-note" label={t("waitlist.note")}>
        <input id="wl-note" className="input" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
    </Dialog>
  );
}

function PromoteDialog({ entry, day, doctors, window: win = WHOLE_DAY, appointments = [], onClose }: { entry: WaitEntry; day: string; doctors: DoctorColumn[]; window?: DayWindow; appointments?: Appointment[]; onClose: () => void }) {
  const first = doctors.find((d) => d.id === entry.preferred_doctor) ?? doctors.find((d) => d.hours) ?? doctors[0];
  // Nothing is picked for her: the entry carries no time of its own, and a highlighted chip the
  // dialog chose itself is a booking nobody asked for.
  const [slot, setSlot] = useState<SlotValue>({ doctor: first?.id ?? 0, start: null, dur: 30 });
  const [error, setError] = useState("");
  const promote = usePromote();
  const submit = () => {
    if (slot.start === null) return setError(t("booking.err.need_time"));
    const span = cairoSpan(day, slot.start, slot.dur);
    promote.mutate(
      { id: entry.id, doctor: slot.doctor, start: span.start, end: span.end, reason: entry.note },
      {
        onSuccess: onClose,
        onError: (e) => {
          setError(bookingError(e));
          if (e instanceof ApiError && e.code === "slot_taken") setSlot((s) => ({ ...s, start: null }));
        },
      },
    );
  };
  return (
    <Dialog title={`${t("waitlist.promote")}: ${entry.patient.full_name}`} onClose={onClose}
      footer={<>
        <button className="btn btn--glass" type="button" disabled={promote.isPending || slot.start === null} onClick={submit}>{t("waitlist.promote_save")}</button>
        <button className="btn btn--secondary" type="button" onClick={onClose}>{t("common.cancel")}</button>
      </>}>
      {error && <div className="err-banner" role="alert">{error}</div>}
      <SlotFields day={day} idp="pr" doctors={doctors} value={slot} onChange={(v) => { setSlot(v); if (v.start !== null) setError(""); }} window={win} appointments={appointments} />
    </Dialog>
  );
}

interface Props {
  day: string; branchId: number; count: number; waiting: WaitEntry[]; doctors: DoctorColumn[];
  late: Appointment[]; canWrite: boolean; now: Date; onOpen: (a: Appointment) => void;
  /** The branch's hours that day: a promoted patient can only take a slot inside them. */
  window?: DayWindow;
  /** The day's appointments: a promoted patient can only take a time nobody holds. */
  appointments?: Appointment[];
  /** The day did not load: an empty queue is not something this screen knows. */
  failed?: boolean;
}

export function WaitlistPanel({ day, branchId, count, waiting, doctors, late, canWrite, now, onOpen, window: win, appointments, failed = false }: Props) {
  const [adding, setAdding] = useState(false);
  const [promoting, setPromoting] = useState<WaitEntry | null>(null);
  const remove = useRemoveWaiting();
  const [removeError, setRemoveError] = useState("");
  return (
    <aside className="waitlist" id="waitlist" aria-label={t("waitlist.title")}>
      <div className="waitlist__head">
        <div className="waitlist__title-row">
          <div className="waitlist__title"><Icon name="queue" /><span>{t("waitlist.title")}</span></div>
        </div>
        <div className={`waitlist__count${count > 0 ? " waitlist__count--active" : ""}`}>
          <span className="waitlist__count-num num" data-testid="waiting-count">{count}</span>
          <span>{t("waitlist.count_label")}</span>
        </div>
        <div className="waitlist__meta"><span>{t("waitlist.order_note")}</span></div>
      </div>
      <div className="waitlist__list scroll-area" id="wlList">
        {late.length > 0 && (
          <>
            <div className="wl-section">{t("waitlist.expected_now")} <span className="num">{late.length}</span></div>
            {late.map((a) => (
              <div className="wl-row wl-row--late" key={`late-${a.id}`}>
                <span className="wl-rank num">{clockFromIso(a.start)}</span>
                <div className="u-min0">
                  <button type="button" className="wl-btn" onClick={() => onOpen(a)}>
                    <div className="wl-head"><span className="wl-name">{a.patient.full_name}</span></div>
                    <div className="wl-meta"><span className="truncate">{a.doctor.full_name}</span></div>
                  </button>
                </div>
              </div>
            ))}
          </>
        )}
        {canWrite && !failed && waiting.length === 0 && <p className="pt-hint">{t("waitlist.empty")}</p>}
        {waiting.map((w, i) => {
          const wait = minutesSince(w.since, now);
          return (
            <div className={`wl-row${i === 0 ? " wl-row--next" : ""}`} key={w.id}>
              <span className="wl-rank">{w.position}</span>
              <div className="u-min0">
                <div className="wl-head">
                  <span className="wl-name">{w.patient.full_name}</span>
                  <span className={`wl-wait-tag${wait >= 40 ? " wl-wait--late" : ""}`}>{minutesText(wait)}</span>
                </div>
                <div className="wl-meta">
                  <span className="num ltr">{formatPhone(w.patient.phone)}</span>
                  {w.note && <><span className="wl-meta__dot" /><span className="truncate">{w.note}</span></>}
                </div>
              </div>
              <div className="wl-actions">
                <button className="wl-wa" type="button" aria-label={`${t("waitlist.promote")} ${w.patient.full_name}`} onClick={() => setPromoting(w)}>
                  <Icon name="clock" />
                </button>
                <button className="icon-btn icon-btn--sm" type="button" aria-label={`${t("waitlist.remove")} ${w.patient.full_name}`} disabled={remove.isPending} onClick={() => { setRemoveError(""); remove.mutate(w.id, { onError: (e) => setRemoveError(bookingError(e)) }); }}>
                  <Icon name="x" />
                </button>
              </div>
            </div>
          );
        })}
      </div>
      {removeError && <div className="err-banner" role="alert" style={{ margin: 8 }}>{removeError}</div>}
      {canWrite && (
        <div className="waitlist__foot">
          <button className="btn btn--secondary btn--block" type="button" onClick={() => setAdding(true)}>
            <Icon name="plus" /><span>{t("waitlist.add")}</span>
          </button>
          <p className="waitlist__note"><Icon name="info" /><span>{t("waitlist.note_first")}</span></p>
        </div>
      )}
      {adding && <AddDialog day={day} branchId={branchId} onClose={() => setAdding(false)} />}
      {promoting && <PromoteDialog entry={promoting} day={day} doctors={doctors} window={win} appointments={appointments} onClose={() => setPromoting(null)} />}
    </aside>
  );
}
