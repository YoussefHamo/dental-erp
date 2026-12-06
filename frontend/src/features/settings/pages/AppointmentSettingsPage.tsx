import { DateField } from "../../../design-system/DateField";
import { useState } from "react";
import { Navigate } from "react-router-dom";

import { t } from "../../../i18n";
import { clockText } from "../../../lib/clock";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import {
  useAddDoctorException,
  useBranchDoctors,
  useBranchSchedule,
  useBranches,
  useDoctorWeek,
  useRemoveDoctorException,
  useSaveBranchHours,
  useSaveBranchSettings,
  useSaveDoctorWeek,
  useStatuses,
} from "../hooks";
import { clinicsCount, clinicsUnit } from "../../../lib/plural";
import { CounterSettings } from "../components/CounterSettings";
import { TimeSelect } from "../components/TimeSelect";
import { parseHhmm } from "../../appointments/time";
import type { DoctorDay, HoursBody, ScheduleDay } from "../types";
import { LoadError } from "../../../design-system/LoadError";
import { useLoadFailure } from "../../../design-system/useLoadFailure";

const WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"];

const hhmm = (value: string | null, fallback: string) =>
  value ? value.slice(0, 5) : fallback;

/** A stored "HH:mm" as the sentence reads it: "9:00 AM". The draft itself stays 24-hour. */
const readable = (value: string) => clockText(parseHhmm(value));

interface HoursRow {
  closed: boolean;
  open: string;
  close: string;
}

function hoursFrom(rows: ScheduleDay[]): Record<number, HoursRow> {
  const out: Record<number, HoursRow> = {};
  for (const row of rows) {
    out[row.weekday] = {
      closed: row.open_time === null,
      open: hhmm(row.open_time, "09:00"),
      close: hhmm(row.close_time, "23:00"),
    };
  }
  return out;
}

function describeHours(previous: ScheduleDay[], next: Record<number, HoursRow>): string[] {
  const lines: string[] = [];
  for (const row of previous) {
    const now = next[row.weekday];
    if (!now) continue;
    const wasOpen = row.open_time !== null;
    const wasRaw = `${hhmm(row.open_time, "")}–${hhmm(row.close_time, "")}`;
    const was = `${readable(hhmm(row.open_time, ""))}–${readable(hhmm(row.close_time, ""))}`;
    if (now.closed && wasOpen) lines.push(`الفرع هيبقى مقفول يوم ${WEEKDAYS[row.weekday]}.`);
    if (!now.closed && !wasOpen) {
      lines.push(`الفرع هيفتح يوم ${WEEKDAYS[row.weekday]} من ${readable(now.open)} لـ ${readable(now.close)}.`);
    }
    if (!now.closed && wasOpen && `${now.open}–${now.close}` !== wasRaw) {
      lines.push(
        `مواعيد ${WEEKDAYS[row.weekday]} بتتغير من ${was} إلى ${readable(now.open)}–${readable(now.close)}.`,
      );
    }
  }
  return lines;
}

interface WeekRow {
  on: boolean;
  start: string;
  end: string;
  breakStart: string;
  breakEnd: string;
  /** The clinic row the day sits in, as the id the select holds. Empty means no clinic. */
  clinic: string;
}

function weekFrom(days: DoctorDay[]): Record<number, WeekRow> {
  const out: Record<number, WeekRow> = {};
  for (let weekday = 0; weekday < 7; weekday += 1) {
    const row = days.find((d) => d.weekday === weekday);
    out[weekday] = {
      on: !!row,
      start: row ? hhmm(row.start_time, "10:00") : "10:00",
      end: row ? hhmm(row.end_time, "17:00") : "17:00",
      breakStart: row?.break_start ? hhmm(row.break_start, "13:00") : "",
      breakEnd: row?.break_end ? hhmm(row.break_end, "14:00") : "",
      clinic: row?.clinic != null ? String(row.clinic) : "",
    };
  }
  return out;
}

/** What the review says before a week is saved. Clinics are named the way the branch named them;
 *  a day with no clinic row falls back to its old number so nothing reads as nameless. */
function describeWeek(
  doctorName: string,
  days: DoctorDay[],
  next: Record<number, WeekRow>,
  clinicName: (id: string) => string,
  fallback: (number: number | null | undefined) => string,
): string[] {
  const lines: string[] = [];
  for (let weekday = 0; weekday < 7; weekday += 1) {
    const now = next[weekday];
    if (!now) continue;
    const before = days.find((d) => d.weekday === weekday);
    if (now.on && !before) {
      lines.push(
        `${doctorName} هيتضاف يوم ${WEEKDAYS[weekday]} من ${readable(now.start)} لـ ${readable(now.end)}` +
          (now.clinic ? ` في ${clinicName(now.clinic)}.` : "."),
      );
    } else if (!now.on && before) {
      lines.push(`${doctorName} هيشيل يوم ${WEEKDAYS[weekday]} من جدوله.`);
    } else if (now.on && before) {
      const wasRaw = `${hhmm(before.start_time, "")}–${hhmm(before.end_time, "")}`;
      const was = `${readable(hhmm(before.start_time, ""))}–${readable(hhmm(before.end_time, ""))}`;
      const changes: string[] = [];
      if (`${now.start}–${now.end}` !== wasRaw) {
        changes.push(`المواعيد من ${was} إلى ${readable(now.start)}–${readable(now.end)}`);
      }
      const beforeClinic = before.clinic != null ? String(before.clinic) : "";
      if (now.clinic !== beforeClinic) {
        const was = beforeClinic ? clinicName(beforeClinic) : fallback(before.clinic_number);
        changes.push(
          now.clinic ? `العيادة من ${was} إلى ${clinicName(now.clinic)}` : `إلغاء ${was}`,
        );
      }
      if (changes.length > 0) lines.push(`${doctorName} يوم ${WEEKDAYS[weekday]}: ${changes.join("، ")}.`);
    }
  }
  return lines;
}

function weekBody(next: Record<number, WeekRow>): DoctorDay[] {
  return Object.entries(next)
    .filter(([, row]) => row.on)
    .map(([weekday, row]) => ({
      weekday: Number(weekday),
      start_time: row.start,
      end_time: row.end,
      break_start: row.breakStart || null,
      break_end: row.breakEnd || null,
      clinic: row.clinic ? Number(row.clinic) : null,
    }));
}

function refusal(err: unknown): string {
  if (err instanceof ApiError && err.message) return err.message;
  return t("perm.err.generic");
}

/** Settings → المواعيد: the branch's week, its clinics, the durations, and each doctor's week. */
export function AppointmentSettingsPage() {
  const me = useMe();
  const allowed = me.data?.permissions.includes("schedule.manage") ?? false;
  const branches = useBranches(allowed);
  const statuses = useStatuses(allowed);
  // No effects: the screen reads what the server sent until the person edits it, so a refetch
  // never throws away typing, and a change of branch or doctor drops the draft instead.
  const [pickedBranch, setPickedBranch] = useState<number | null>(null);
  const [pickedDoctor, setPickedDoctor] = useState<number | null>(null);

  const branchRows = branches.data ?? [];
  const branchId = pickedBranch ?? branchRows[0]?.id ?? null;

  const schedule = useBranchSchedule(branchId, allowed);
  const fail = useLoadFailure(schedule);
  // Without the branch list there is no branch to read a week for, and a query that is disabled
  // reads as pending forever: the card sat on "جارٍ التحميل…" with nothing to retry (reviewer, 6 Dec).
  const branchesFail = useLoadFailure(branches);
  const saveHours = useSaveBranchHours(branchId ?? 0);
  const saveSettings = useSaveBranchSettings(branchId ?? 0);
  const doctors = useBranchDoctors(branchId, allowed);
  const doctorRows = doctors.data ?? [];
  const doctorId = pickedDoctor ?? doctorRows[0]?.id ?? null;
  const week = useDoctorWeek(branchId, doctorId, allowed);
  const doctorsFail = useLoadFailure(doctors);
  const weekFail = useLoadFailure(week);
  // The card draws one failure for every read it is built on, not the first one. The guard used to
  // watch the branch and the schedule only, so a night when hosting failed just `/branches/1/doctors/`
  // still printed "مفيش دكاترة على الفرع ده." - a claim about a list it had never read. The error
  // sweep missed it because the sweep fails every call at once; one read failing is what happens.
  const blocked = [branchesFail, fail, doctorsFail, weekFail].find((f) => f.failed) ?? fail;
  const retryBlocked = () => {
    if (branchesFail.failed) void branches.refetch();
    else if (doctorsFail.failed) void doctors.refetch();
    else if (weekFail.failed) void week.refetch();
    else void schedule.refetch();
  };
  const saveWeek = useSaveDoctorWeek(branchId ?? 0, doctorId ?? 0);
  const addException = useAddDoctorException(branchId ?? 0, doctorId ?? 0);
  const removeException = useRemoveDoctorException();

  const [hoursDraft, setHoursDraft] = useState<Record<number, HoursRow> | null>(null);
  const [clinicsDraft, setClinicsDraft] = useState<string | null>(null);
  const [durationsDraft, setDurationsDraft] = useState<number[] | null>(null);
  const [weekDraft, setWeekDraft] = useState<Record<number, WeekRow> | null>(null);
  const [review, setReview] = useState<{ lines: string[]; run: () => Promise<void> } | null>(null);
  const [msg, setMsg] = useState("");
  const [exDate, setExDate] = useState("");
  const [exOff, setExOff] = useState(true);
  const [exStart, setExStart] = useState("10:00");
  const [exEnd, setExEnd] = useState("14:00");
  const [exClinic, setExClinic] = useState("");
  const [exMsg, setExMsg] = useState("");

  const data = schedule.data;
  const hours = hoursDraft ?? hoursFrom(data?.hours ?? []);
  const clinics = clinicsDraft ?? String(data?.clinics_count ?? 13);
  const durations = durationsDraft ?? data?.slot_durations ?? [];
  const weekRows = weekDraft ?? weekFrom(week.data?.days ?? []);
  // The drafts start from what the server sent, so an update reads the current value, not null.
  const setHours = (next: (now: Record<number, HoursRow>) => Record<number, HoursRow>) =>
    setHoursDraft((draft) => next(draft ?? hours));
  const setClinics = (value: string) => setClinicsDraft(value);
  const setDurations = (next: (now: number[]) => number[]) =>
    setDurationsDraft((draft) => next(draft ?? durations));
  const setWeekRows = (next: (now: Record<number, WeekRow>) => Record<number, WeekRow>) =>
    setWeekDraft((draft) => next(draft ?? weekRows));

  const doctorName = doctorRows.find((d) => d.id === doctorId)?.full_name ?? "";
  // The branch's clinics as rows: the week and an exception pick one by name, never by number.
  const clinicRows = data?.clinics ?? [];
  const clinicName = (id: string) => clinicRows.find((c) => String(c.id) === id)?.name ?? "";
  // A day saved before clinics were rows still reads by its number, so nothing shows as nameless.
  const numberLabel = (number: number | null | undefined) =>
    number ? `${t("booking.clinic")} ${number}` : t("sched.no_clinic");

  if (me.isPending) return <p className="muted">{t("common.loading")}</p>;
  if (me.data && !allowed) return <Navigate to="/" replace />;

  const askHours = () => {
    setMsg("");
    // A day that closes before it opens would be a branch trading past midnight, which is not
    // supported: say so here rather than let the server's refusal be the first the person hears.
    const overnight = Object.entries(hours).find(([, row]) => {
      if (row.closed) return false;
      // A closing time of 00:00 is midnight at the end of that day, not the start of it.
      const close = row.close === "00:00" ? 24 * 60 : parseHhmm(row.close);
      return close <= parseHhmm(row.open);
    });
    if (overnight) {
      setMsg(t("sched.err.overnight"));
      return;
    }
    const lines = describeHours(data?.hours ?? [], hours);
    if (lines.length === 0) {
      setMsg(t("perm.nothing_changed"));
      return;
    }
    const body: HoursBody[] = Object.entries(hours)
      .filter(([, row]) => !row.closed)
      .map(([weekday, row]) => ({
        weekday: Number(weekday),
        open_time: row.open,
        close_time: row.close,
      }));
    setReview({
      lines,
      run: async () => {
        await saveHours.mutateAsync(body);
      },
    });
  };

  const askSettings = () => {
    setMsg("");
    const next = Number(clinics);
    const lines: string[] = [];
    if (data && next !== data.clinics_count) {
      lines.push(`عدد العيادات بيتغير من ${clinicsCount(data.clinics_count)} إلى ${clinicsCount(next)}.`);
    }
    if (data && durations.join(",") !== data.slot_durations.join(",")) {
      lines.push(`مدد الحجز المتاحة بقت: ${durations.join("، ")} دقيقة.`);
    }
    if (lines.length === 0) {
      setMsg(t("perm.nothing_changed"));
      return;
    }
    setReview({
      lines,
      run: async () => {
        await saveSettings.mutateAsync({ clinics_count: next, slot_durations: durations });
      },
    });
  };

  const askWeek = () => {
    setMsg("");
    const lines = describeWeek(doctorName, week.data?.days ?? [], weekRows, clinicName, numberLabel);
    if (lines.length === 0) {
      setMsg(t("perm.nothing_changed"));
      return;
    }
    setReview({
      lines,
      run: async () => {
        await saveWeek.mutateAsync(weekBody(weekRows));
      },
    });
  };

  const confirm = async () => {
    if (!review) return;
    setMsg("");
    try {
      await review.run();
      setReview(null);
    } catch (err) {
      setReview(null);
      setMsg(refusal(err));
    }
  };

  const submitException = async () => {
    setExMsg("");
    try {
      await addException.mutateAsync({
        date: exDate,
        day_off: exOff,
        start_time: exOff ? null : exStart,
        end_time: exOff ? null : exEnd,
        clinic: exOff || !exClinic ? null : Number(exClinic),
      });
      setExDate("");
    } catch (err) {
      setExMsg(refusal(err));
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("sched.title")}</h1>
          <p className="page-head__sub">{t("sched.sub")}</p>
        </div>
        <div className="spacer" />
        <div className="field">
          <label className="field__label" htmlFor="sched-branch">
            {t("perm.branch")}
          </label>
          <div className="select-wrap">
            <select
              className="select"
              id="sched-branch"
              value={branchId ?? ""}
              onChange={(e) => {
                setPickedBranch(Number(e.target.value));
                setPickedDoctor(null);
                setHoursDraft(null);
                setClinicsDraft(null);
                setDurationsDraft(null);
                setWeekDraft(null);
                setReview(null);
              }}
            >
              {branchRows.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name_ar}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}

      {review && (
        <div className="card" role="dialog" aria-label={t("perm.confirm_title")}>
          <div className="card__head">
            <div>
              <div className="card__title">{t("perm.confirm_title")}</div>
              <div className="card__sub">{t("perm.confirm_sub")}</div>
            </div>
          </div>
          <div className="card__body">
            <ul className="perm-review">
              {review.lines.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
            <div className="pt-form__actions">
              <button className="btn btn--glass" type="button" onClick={() => void confirm()}>
                {t("perm.confirm_save")}
              </button>
              <button className="btn btn--ghost" type="button" onClick={() => setReview(null)}>
                {t("perm.back_to_edit")}
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card__head">
          <div>
            <div className="card__title">{t("sched.hours")}</div>
            <div className="card__sub">{t("sched.hours_hint")}</div>
          </div>
        </div>
        {blocked.failed ? (
          <div className="card__body">
            <LoadError
              error={blocked.error}
              message={t("sched.load_error")}
              onRetry={retryBlocked}
              small
            />
          </div>
        ) : schedule.isPending ? (
          <div className="card__body muted">{t("common.loading")}</div>
        ) : (
          <div className="card__body">
            <table className="lines perm-table">
              <thead>
                <tr>
                  <th>{t("sched.day")}</th>
                  <th>{t("sched.open")}</th>
                  <th>{t("sched.close")}</th>
                  <th>{t("sched.closed")}</th>
                </tr>
              </thead>
              <tbody>
                {WEEKDAYS.map((label, weekday) => {
                  const row = hours[weekday];
                  if (!row) return null;
                  return (
                    <tr key={weekday}>
                      <td>{label}</td>
                      <td>
                        <TimeSelect
                          id={`hours-open-${weekday}`}
                          label={`${label} ${t("sched.open")}`}
                          value={row.open}
                          disabled={row.closed}
                          onChange={(next) => setHours((now) => ({ ...now, [weekday]: { ...row, open: next } }))}
                        />
                      </td>
                      <td>
                        <TimeSelect
                          id={`hours-close-${weekday}`}
                          label={`${label} ${t("sched.close")}`}
                          value={row.close}
                          disabled={row.closed}
                          onChange={(next) => setHours((now) => ({ ...now, [weekday]: { ...row, close: next } }))}
                        />
                      </td>
                      <td>
                        <label className="check">
                          <input
                            type="checkbox"
                            checked={row.closed}
                            onChange={(e) =>
                              setHours((now) => ({
                                ...now,
                                [weekday]: { ...row, closed: e.target.checked },
                              }))
                            }
                          />
                          <span>{t("sched.closed")}</span>
                        </label>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="perm-note">{t("sched.timezone_note")}</p>
            {data?.hours.every((h) => h.is_default) && (
              <p className="perm-note">{t("sched.default_note")}</p>
            )}
            <div className="pt-form__actions">
              <button className="btn btn--glass" type="button" onClick={askHours}>
                {t("sched.save_hours")}
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card__head">
          <div>
            <div className="card__title">{t("sched.clinics")}</div>
            <div className="card__sub">{t("sched.clinics_hint")}</div>
          </div>
        </div>
        <div className="card__body">
          <div className="pt-form__grid">
            <div className="field">
              <label className="field__label" htmlFor="sched-clinics-count">
                {t("sched.clinics_count")}
              </label>
              <div className="field__with-unit">
                <input
                  className="input"
                  id="sched-clinics-count"
                  type="number"
                  min={1}
                  max={40}
                  value={clinics}
                  onChange={(e) => setClinics(e.target.value)}
                />
                <span className="field__unit">{clinicsUnit(Number(clinics) || 0)}</span>
              </div>
            </div>
          </div>
          <div className="field">
            <span className="field__label">{t("sched.durations")}</span>
            <div className="perm-branches">
              {(data?.allowed_durations ?? [15, 30, 45, 60, 90, 120]).map((d) => (
                <label className="check" key={d}>
                  <input
                    type="checkbox"
                    checked={durations.includes(d)}
                    onChange={() =>
                      setDurations((now) =>
                        now.includes(d) ? now.filter((x) => x !== d) : [...now, d].sort((a, b) => a - b),
                      )
                    }
                  />
                  <span className="num">{d}</span>
                </label>
              ))}
            </div>
            <span className="field__hint">{t("sched.durations_hint")}</span>
          </div>
          <div className="pt-form__actions">
            <button className="btn btn--glass" type="button" onClick={askSettings}>
              {t("sched.save_settings")}
            </button>
          </div>
        </div>
      </div>

      {branchId !== null && (
        <CounterSettings
          branchId={branchId}
          clinics={data?.clinics ?? []}
          counters={data?.counters ?? []}
        />
      )}

      <div className="card">
        <div className="card__head">
          <div>
            <div className="card__title">{t("sched.doctor_week")}</div>
            <div className="card__sub">{t("sched.doctor_week_hint")}</div>
          </div>
          <div className="spacer" />
          <div className="field">
            <label className="field__label" htmlFor="sched-doctor">
              {t("sched.doctor")}
            </label>
            <div className="select-wrap">
              <select
                className="select"
                id="sched-doctor"
                value={doctorId ?? ""}
                onChange={(e) => {
                  setPickedDoctor(Number(e.target.value));
                  setWeekDraft(null);
                  setReview(null);
                }}
              >
                {doctorRows.length === 0 && !blocked.failed && <option value="">{t("sched.no_doctors")}</option>}
                {doctorRows.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
        {doctorId === null ? (
          // "no doctors on this branch" is a claim about the list; a failed read cannot make it,
          // and the hours card above already carries the failure.
          blocked.failed ? null : <div className="card__body muted">{t("sched.no_doctors")}</div>
        ) : weekFail.failed ? (
          // A failed week read drew an empty seven-row grid, which reads as "this doctor works no
          // days" - and the save button would then write that grid back over a real week.
          <div className="card__body">
            <LoadError error={weekFail.error} message={t("sched.week_load_error")} onRetry={retryBlocked} small />
          </div>
        ) : week.isPending ? (
          <div className="card__body muted">{t("common.loading")}</div>
        ) : (
          <div className="card__body">
            <table className="lines perm-table">
              <thead>
                <tr>
                  <th>{t("sched.day")}</th>
                  <th>{t("sched.works")}</th>
                  <th>{t("sched.from")}</th>
                  <th>{t("sched.to")}</th>
                  <th>{t("sched.break")}</th>
                  <th>{t("sched.clinic")}</th>
                </tr>
              </thead>
              <tbody>
                {WEEKDAYS.map((label, weekday) => {
                  const row = weekRows[weekday];
                  if (!row) return null;
                  return (
                    <tr key={weekday}>
                      <td>{label}</td>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`${label} ${t("sched.works")}`}
                          checked={row.on}
                          onChange={(e) =>
                            setWeekRows((now) => ({ ...now, [weekday]: { ...row, on: e.target.checked } }))
                          }
                        />
                      </td>
                      <td>
                        <TimeSelect
                          id={`week-start-${weekday}`}
                          label={`${label} ${t("sched.from")}`}
                          value={row.start}
                          disabled={!row.on}
                          onChange={(next) => setWeekRows((now) => ({ ...now, [weekday]: { ...row, start: next } }))}
                        />
                      </td>
                      <td>
                        <TimeSelect
                          id={`week-end-${weekday}`}
                          label={`${label} ${t("sched.to")}`}
                          value={row.end}
                          disabled={!row.on}
                          onChange={(next) => setWeekRows((now) => ({ ...now, [weekday]: { ...row, end: next } }))}
                        />
                      </td>
                      <td>
                        <TimeSelect
                          id={`week-break-${weekday}`}
                          label={`${label} ${t("sched.break")}`}
                          value={row.breakStart}
                          disabled={!row.on}
                          emptyLabel={t("sched.no_break")}
                          onChange={(next) =>
                            setWeekRows((now) => ({ ...now, [weekday]: { ...row, breakStart: next } }))
                          }
                        />
                      </td>
                      <td>
                        <div className="select-wrap">
                          <select
                            className="select"
                            value={row.clinic}
                            disabled={!row.on}
                            aria-label={`${label} ${t("sched.clinic")}`}
                            onChange={(e) =>
                              setWeekRows((now) => ({ ...now, [weekday]: { ...row, clinic: e.target.value } }))
                            }
                          >
                            <option value="">{t("sched.no_clinic")}</option>
                            {clinicRows.map((c) => (
                              <option key={c.id} value={c.id}>
                                {c.name}
                              </option>
                            ))}
                          </select>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {clinicRows.length === 0 && (
              <p className="field__hint">{t("sched.no_clinics_yet")}</p>
            )}
            <div className="pt-form__actions">
              <button className="btn btn--glass" type="button" onClick={askWeek}>
                {t("sched.save_week")}
              </button>
            </div>

            <section className="sched-exceptions" aria-labelledby="sched-exceptions-title">
              <header className="sched-exceptions__head">
                <h3 className="sched-exceptions__title" id="sched-exceptions-title">
                  {t("sched.exceptions")}
                </h3>
                <p className="field__hint">{t("sched.exceptions_hint")}</p>
              </header>
              <div className="sched-exceptions__form">
                <label className="field">
                  <span className="field__label">{t("sched.exception_date")}</span>
                  <DateField
                    label={t("sched.exception_date")}
                    value={exDate}
                    onChange={setExDate}
                  />
                </label>
                <label className="check">
                  <input type="checkbox" checked={exOff} onChange={(e) => setExOff(e.target.checked)} />
                  <span>{t("sched.day_off")}</span>
                </label>
                {!exOff && (
                  <>
                    <TimeSelect
                      id="exception-from"
                      label={t("sched.from")}
                      value={exStart}
                      onChange={setExStart}
                    />
                    <TimeSelect
                      id="exception-to"
                      label={t("sched.to")}
                      value={exEnd}
                      onChange={setExEnd}
                    />
                    {/* The clinic the doctor sits in on that date: an extra shift with none is a
                        doctor no counter can show. */}
                    <label className="field">
                      <span className="field__label">{t("sched.clinic")}</span>
                      <div className="select-wrap">
                        <select
                          className="select"
                          value={exClinic}
                          aria-label={t("sched.exception_clinic")}
                          onChange={(e) => setExClinic(e.target.value)}
                        >
                          <option value="">{t("sched.no_clinic")}</option>
                          {clinicRows.map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.name}
                            </option>
                          ))}
                        </select>
                      </div>
                    </label>
                  </>
                )}
                <button
                  className="btn btn--secondary btn--sm"
                  type="button"
                  disabled={!exDate || addException.isPending}
                  onClick={() => void submitException()}
                >
                  {t("sched.add_exception")}
                </button>
              </div>
              {exMsg && (
                <p className="field__error" role="alert">
                  {exMsg}
                </p>
              )}
              {(week.data?.exceptions ?? []).length > 0 && (
                <table className="lines perm-table sched-exceptions__table">
                  <thead>
                    <tr>
                      <th>{t("sched.exception_date")}</th>
                      <th>{t("sched.exception_what")}</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {(week.data?.exceptions ?? []).map((row) => (
                      <tr key={row.id}>
                        <td>
                          <span className="num">{row.date}</span>
                        </td>
                        <td>
                          {row.day_off
                            ? t("sched.day_off")
                            : `${row.start_time ?? ""}–${row.end_time ?? ""}`}
                          {!row.day_off && row.clinic_name && (
                            <span className="muted"> · {row.clinic_name}</span>
                          )}
                        </td>
                        <td>
                          <button
                            className="btn btn--ghost btn--sm"
                            type="button"
                            onClick={() => void removeException.mutateAsync(row.id)}
                          >
                            {t("sched.remove")}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card__head">
          <div>
            <div className="card__title">{t("sched.statuses")}</div>
            <div className="card__sub">{t("sched.statuses_hint")}</div>
          </div>
        </div>
        <div className="card__body">
          <ul className="perm-review">
            {(statuses.data ?? []).map((row) => (
              <li key={row.code}>
                <b>{row.name_ar}</b> <span className="num caption">{row.code}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </>
  );
}
