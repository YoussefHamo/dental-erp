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
  const rows = new Map<
    string,
    { clinicId: number | null; name: string; count: number; cancelled: number; doctors: number }
  >();
  for (const doctor of data.doctors) {
    const name = doctor.hours?.clinic_name ?? t("sched.no_clinic");
    const row = rows.get(name) ?? {
      clinicId: doctor.hours?.clinic ?? null,
      name,
      count: 0,
      cancelled: 0,
      doctors: 0,
    };
    row.doctors += 1;
    rows.set(name, row);
  }
  // Count what the grid draws. The column keeps a cancelled visit in its slot - a receptionist
  // should see it sitting there, not have it vanish - so the row counts it too, and names the
  // cancellations beside the number the way the day's counter line does: "36 · 1 ملغي". A row that
  // left them out promised 35 while the column it opens showed 36 (reviewer, 6 Dec).
  for (const appointment of data.appointments) {
    const doctor = data.doctors.find((d) => d.id === appointment.doctor.id);
    const name = doctor?.hours?.clinic_name ?? t("sched.no_clinic");
    const row = rows.get(name);
    if (!row) continue;
    row.count += 1;
    if (appointment.status === "cancelled") row.cancelled += 1;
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
                <span className="clinics__count num">
                  {row.count}
                  {row.cancelled > 0 && (
                    <> · <span className="num">{row.cancelled}</span> {t("status.cancelled")}</>
                  )}
                </span>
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
