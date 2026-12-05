import { clockText } from "../../../lib/clock";
import { DAY_END, DAY_START, STEP, hhmm, parseHhmm } from "../../appointments/time";

/** Every quarter hour of the day, 12:00 AM to 11:45 PM.
 *
 * A native <input type="time"> draws its value in the browser's locale, which is how an Arabic
 * screen ended up saying "09:00 AM". A select reads the same everywhere and cannot hold a value the
 * server would refuse. The value stays "HH:mm" 24-hour text - the same value the old control saved -
 * and only the label is 12-hour: "9:00 AM".
 *
 * The list covers the whole day because the centre sets its own hours (spec 05). "12:00 AM" is
 * both the first option and, as a closing time, midnight at the end of that day. */
const QUARTERS = Array.from({ length: (DAY_END - DAY_START) / STEP }, (_, i) =>
  hhmm(DAY_START + i * STEP),
);

export function TimeSelect({
  id,
  label,
  value,
  disabled,
  emptyLabel,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  disabled?: boolean;
  /** Given, the field may also be left empty (a doctor with no break). */
  emptyLabel?: string;
  onChange: (next: string) => void;
}) {
  // A value the server sent that is not on the quarter hour is kept as it is, never rounded here.
  const options = QUARTERS.includes(value) ? QUARTERS : [...QUARTERS, value].sort();
  return (
    <div className="select-wrap select-wrap--ltr">
      <select
        className="select num"
        id={id}
        aria-label={label}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      >
        {emptyLabel !== undefined && <option value="">{emptyLabel}</option>}
        {options.map((option) => (
          <option key={option} value={option}>
            {clockText(parseHhmm(option))}
          </option>
        ))}
      </select>
    </div>
  );
}
