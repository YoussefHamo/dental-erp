import { useRef } from "react";

import { formatShortDate } from "../lib/format";
import { Icon } from "./Icon";

/** A field with no value yet shows a dash, never a crash: the settings screen starts an
 *  exception date empty on purpose. */
const shortDay = (day: string) => (day ? formatShortDate(new Date(`${day}T12:00:00Z`)) : "—");

/** A date shown as a date, not as a bare numeric field.
 *
 * A native `<input type="date">` prints whatever order the browser's locale says - 12/05/2026
 * for 5 December on an American locale - and the `lang` attribute does not change it. So the
 * value a person reads is this button, in the same words the rest of the app prints a date in,
 * and the native input behind it only supplies the picker.
 */
export function DateField({
  id,
  label,
  value,
  min,
  max,
  onChange,
  className,
}: {
  id?: string;
  label?: string;
  value: string;
  min?: string;
  max?: string;
  onChange: (next: string) => void;
  className?: string;
}) {
  const picker = useRef<HTMLInputElement>(null);
  return (
    <span className={`date-field${className ? ` ${className}` : ""}`}>
      <button
        type="button"
        className="input date-field__value date"
        aria-label={label}
        onClick={() => {
          const input = picker.current;
          if (!input) return;
          if (typeof input.showPicker === "function") input.showPicker();
          else input.focus();
        }}
      >
        <Icon name="calendar" /> {shortDay(value)}
      </button>
      <input
        ref={picker}
        id={id}
        className="date-field__native"
        type="date"
        aria-label={label}
        value={value}
        min={min}
        max={max}
        onChange={(e) => e.target.value && onChange(e.target.value)}
      />
    </span>
  );
}
