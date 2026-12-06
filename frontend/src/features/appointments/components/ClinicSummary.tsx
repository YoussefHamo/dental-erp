import { t } from "../../../i18n";
import { appointmentsCount } from "../../../lib/plural";
import type { DaySchedule } from "../types";

interface Props {
  data: DaySchedule;
  /** The counter that holds the clinic, and the clinic itself so the grid can scroll to it. */
  onPick: (counterId: number, clinicId: number | null) => void;
}

/** Clinics read in their own order, not the alphabet's: عيادة 2 comes before عيادة 10, and the
 *  same number's بيدو before its كبار. A row with no clinic (بدون عيادة) stays at the top. */
const clinicNumber = (name: string) => {
  const found = name.match(/\d+/);
  return found ? Number(found[0]) : -1;
};
const clinicKind = (name: string) => (name.includes("بيدو") ? 0 : name.includes("كبار") ? 1 : 2);

/** كل العيادات, as a summary rather than eighteen columns.
 *
 * One row per clinic with the day's count, and a press opens the counter that clinic sits in -
 * which is the grid a person can read. A clinic with doctors but no bookings still gets its row,
 * because "nothing today" is information.
 */
export function ClinicSummary({ data, onPick }: Props) {
  const rows = new Map<string, { clinicId: number | null; name: string; count: number; doctors: number }>();
  for (const doctor of data.doctors) {
    const name = doctor.hours?.clinic_name ?? t("sched.no_clinic");
    const row = rows.get(name) ?? { clinicId: doctor.hours?.clinic ?? null, name, count: 0, doctors: 0 };
    row.doctors += 1;
    rows.set(name, row);
  }
  // Count what the grid draws. A cancelled appointment is not a chip in the column, so it is not a
  // row in the summary either - otherwise the row promises 35 and the column it opens says 34.
  for (const appointment of data.appointments) {
    if (appointment.status === "cancelled") continue;
    const doctor = data.doctors.find((d) => d.id === appointment.doctor.id);
    const name = doctor?.hours?.clinic_name ?? t("sched.no_clinic");
    const row = rows.get(name);
    if (row) row.count += 1;
  }
  const counterFor = (clinicId: number | null) =>
    data.counters.find((c) => clinicId !== null && c.clinic_ids.includes(clinicId));

  return (
    <section className="clinics" aria-label={t("booking.all_clinics")}>
      <ul className="clinics__rows">
        {[...rows.values()]
          .sort(
            (a, b) =>
              clinicNumber(a.name) - clinicNumber(b.name) ||
              clinicKind(a.name) - clinicKind(b.name) ||
              a.name.localeCompare(b.name, "ar"),
          )
          .map((row) => {
          const counter = counterFor(row.clinicId);
          return (
            <li key={row.name}>
              <button
                className="clinics__row"
                type="button"
                disabled={!counter}
                onClick={() => counter && onPick(counter.id, row.clinicId)}
              >
                <span className="clinics__name">{row.name}</span>
                <span className="clinics__count num">{row.count}</span>
                <span className="clinics__meta">
                  {appointmentsCount(row.count)} · {counter ? counter.name : t("sched.no_clinic")}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
