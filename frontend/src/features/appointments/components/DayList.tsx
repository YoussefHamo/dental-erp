import { t } from "../../../i18n";
import { clockText } from "../../../lib/clock";
import { appointmentsCount, minutesText } from "../../../lib/plural";

/** A length in its own column reads left to right. minutesText wraps the number in a right-to-left
 *  isolate, which is right inside a sentence and wrong in a cell: there the digits land on the
 *  wrong side of the د and the cell reads "د 15". */
const lengthCell = (n: number) => minutesText(n).replace(/[\u2066\u2067\u2069]/g, "");
import { cairoMinutes } from "../time";
import type { Appointment, DoctorColumn, Status } from "../types";

interface Props {
  day: string;
  appointments: Appointment[];
  doctors: DoctorColumn[];
  filter: Status | "all";
  onOpen: (a: Appointment) => void;
}

/** The day as a list, in time order.
 *
 * On a heavy day a grid is a picture of density, not a schedule: this is the view a person can
 * actually read at six hundred bookings. Every row is one visit, earliest first, with the time,
 * the patient, the doctor and the clinic that doctor sits in that day.
 */
export function DayList({ appointments, doctors, filter, onOpen }: Props) {
  const clinic = new Map(doctors.map((d) => [d.id, d.hours?.clinic_name ?? ""]));
  const rows = appointments
    .filter((a) => filter === "all" || a.status === filter)
    .sort((a, b) => new Date(a.start).getTime() - new Date(b.start).getTime());

  if (rows.length === 0) {
    return (
      <section className="cal" role="status">
        <div className="cal__empty">{t("booking.none_today")}</div>
      </section>
    );
  }

  return (
    <section className="daylist" aria-label={t("booking.view_list")}>
      <div className="daylist__count">{appointmentsCount(rows.length)}</div>
      {/* Without a header row a reader cannot tell the doctor's column from the clinic's. */}
      <div className="daylist__head" aria-hidden="true">
        <span>{t("booking.time")}</span>
        <span>{t("booking.patient")}</span>
        <span>{t("booking.doctor")}</span>
        <span>{t("booking.clinic")}</span>
        <span>{t("booking.duration")}</span>
        <span>{t("booking.status")}</span>
      </div>
      <ol className="daylist__rows">
        {rows.map((a) => {
          const start = cairoMinutes(a.start);
          const len = (new Date(a.end).getTime() - new Date(a.start).getTime()) / 60000;
          return (
            <li key={a.id}>
              <button className="daylist__row" type="button" onClick={() => onOpen(a)}>
                <span className="daylist__time num">{clockText(start)}</span>
                <span className="daylist__name">{a.patient.full_name}</span>
                <span className="daylist__meta">{a.doctor.full_name}</span>
                <span className="daylist__meta">{clinic.get(a.doctor.id) ?? ""}</span>
                <span className="daylist__len num">{lengthCell(len)}</span>
                {/* The dot alone says nothing to someone who has not learnt the colours; the word
                    is what makes the row readable, and the dot keeps the colour scan. */}
                <span className="daylist__status">
                  <span className={`dot dot--${a.status}`} />
                  <span>{t(`status.${a.status}` as never)}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
