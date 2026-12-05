import { t } from "../../../i18n";
import { clockText } from "../../../lib/clock";
import { minutesText } from "../../../lib/plural";
import { Field } from "../../patients/components/Field";
import { DAY_END, DAY_START, DURATIONS, hhmm, parseHhmm, STEP } from "../time";
import type { DoctorColumn } from "../types";

export interface SlotValue { doctor: number; start: number; dur: number }

/** The values stay "HH:mm" 24-hour text; the list reads 12-hour, like every other time. */
const TIMES = Array.from({ length: (DAY_END - DAY_START) / STEP }, (_, i) => hhmm(DAY_START + i * STEP));

export function SlotFields({ idp, doctors, durations, value, onChange }: { idp: string; doctors: DoctorColumn[]; durations?: number[]; value: SlotValue; onChange: (v: SlotValue) => void }) {
  return (
    <>
      <Field id={`${idp}-doc`} label={t("booking.doctor")} required>
        <div className="select-wrap">
          <select id={`${idp}-doc`} className="select" value={value.doctor} onChange={(e) => onChange({ ...value, doctor: Number(e.target.value) })}>
            {doctors.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
          </select>
        </div>
      </Field>
      <div className="dlg__row">
        <Field id={`${idp}-time`} label={t("booking.time")} required>
          <div className="select-wrap select-wrap--ltr">
            <select id={`${idp}-time`} className="select num" value={hhmm(value.start)} onChange={(e) => onChange({ ...value, start: parseHhmm(e.target.value) })}>
              {TIMES.map((x) => <option key={x} value={x}>{clockText(parseHhmm(x))}</option>)}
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
      </div>
    </>
  );
}
