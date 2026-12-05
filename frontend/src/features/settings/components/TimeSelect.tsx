import { DAY_END, DAY_START, STEP, hhmm } from "../../appointments/time";

/** Every quarter hour of the centre's day, as 24-hour text.
 *
 * A native <input type="time"> draws its value in the browser's locale, which is how an Arabic
 * screen ended up saying "09:00 AM". A select of "09:00" strings reads the same everywhere and
 * cannot hold a value the server would refuse. */
const QUARTERS = Array.from({ length: (DAY_END - DAY_START) / STEP + 1 }, (_, i) =>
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
            {option}
          </option>
        ))}
      </select>
    </div>
  );
}
