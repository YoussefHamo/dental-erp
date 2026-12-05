import { useEffect } from "react";

import { t } from "../../../i18n";
import { clockText } from "../../../lib/clock";
import { minutesText } from "../../../lib/plural";
import { Field } from "../../patients/components/Field";
import { daySlots, DURATIONS, WHOLE_DAY, type DayWindow } from "../time";
import type { Appointment, DoctorColumn } from "../types";

export interface SlotValue { doctor: number; start: number; dur: number }

/** Doctor, then the times the day actually offers for that doctor and that length.
 *
 * The times are a list of the day's slots, not a native select: a time someone is already booked
 * into has to be visible and refuse to be picked, and two patients at one time for one doctor is
 * the one thing this screen exists to prevent. The value stays minutes since midnight, and the
 * server refuses an overlap on its own whatever this list says.
 */
export function SlotFields({
  idp,
  doctors,
  durations,
  value,
  onChange,
  window: win = WHOLE_DAY,
  appointments = [],
  excludeId,
}: {
  idp: string;
  doctors: DoctorColumn[];
  durations?: number[];
  value: SlotValue;
  onChange: (v: SlotValue) => void;
  window?: DayWindow;
  /** The day's appointments, so a time already taken can be shown as taken. */
  appointments?: Appointment[];
  /** The visit being moved or resized: it does not block itself. */
  excludeId?: number;
}) {
  const doctor = doctors.find((d) => d.id === value.doctor) ?? doctors[0] ?? null;
  const slots = daySlots(value.doctor, doctor?.hours ?? null, win, appointments, value.dur, excludeId);
  const free = slots.filter((s) => !s.taken);
  const picked = slots.find((s) => s.start === value.start && !s.taken) ?? null;

  // A time that was free when it was picked can be taken, or out of range, by the time the doctor
  // or the length changes. Move to the first free time rather than leave a stale value that the
  // save would carry: nothing here can submit a time the list does not offer.
  useEffect(() => {
    if (picked !== null) return;
    const next = free[0];
    if (next) onChange({ ...value, start: next.start });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value.doctor, value.dur, slots.length, free.length, picked === null]);

  return (
    <>
      <Field id={`${idp}-doc`} label={t("booking.doctor")} required>
        <div className="select-wrap">
          <select id={`${idp}-doc`} className="select" value={value.doctor} onChange={(e) => onChange({ ...value, doctor: Number(e.target.value) })}>
            {doctors.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
          </select>
        </div>
      </Field>
      <Field id={`${idp}-dur`} label={t("booking.duration")} required>
        <div className="select-wrap">
          <select id={`${idp}-dur`} className="select" value={value.dur} onChange={(e) => onChange({ ...value, dur: Number(e.target.value) })}>
            {(durations && durations.length > 0 ? durations : DURATIONS).map((d) => (
              <option key={d} value={d}>{minutesText(d)}</option>
            ))}
          </select>
        </div>
      </Field>
      <Field id={`${idp}-time`} label={t("booking.time")} required>
        <div className="slot-picker" role="group" aria-label={t("booking.time")} id={`${idp}-time`}>
          {slots.length === 0 && <p className="pt-hint">{t("booking.no_times")}</p>}
          {slots.map((s) => (
            <button
              key={s.start}
              type="button"
              className={`slot-chip${s.taken ? " slot-chip--booked" : ""}${picked?.start === s.start ? " is-picked" : ""}`}
              aria-pressed={picked?.start === s.start}
              aria-disabled={s.taken || undefined}
              disabled={s.taken}
              onClick={() => onChange({ ...value, start: s.start })}
            >
              <span className="num">{clockText(s.start)}</span>
              {s.taken && <span className="slot-chip__flag">{t("booking.booked")}</span>}
            </button>
          ))}
        </div>
        {slots.length > 0 && free.length === 0 && <p className="field__hint">{t("booking.all_booked")}</p>}
      </Field>
    </>
  );
}
