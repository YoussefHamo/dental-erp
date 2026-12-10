import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { useLoadFailure } from "../../../design-system/useLoadFailure";
import { t, type MessageKey } from "../../../i18n";
import { appointmentsCount, doctorsCount } from "../../../lib/plural";
import { shortDate } from "../../../lib/format";
import { useLiveSignal } from "../../../lib/live";
import { useMe } from "../../auth/hooks";
import { useBranch } from "../../shell/branchContext";
import { AppointmentDialog } from "../components/AppointmentDialog";
import { BookingDialog } from "../components/BookingDialog";
import { bookingError } from "../components/errors";
import { ClinicSummary } from "../components/ClinicSummary";
import { DayCalendar } from "../components/DayCalendar";
import { DayList } from "../components/DayList";
import { WaitlistPanel } from "../components/WaitlistPanel";
import { useMove, useSchedule } from "../hooks";
import { addDays, cairoIso, cairoToday, dayWindow, isLate, parseHhmm } from "../time";
import { STATUSES, type Appointment, type Status } from "../types";
import type { SlotValue } from "../components/SlotFields";

const WEEKDAYS = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"];
const weekday = (day: string) => WEEKDAYS[new Date(`${day}T12:00:00Z`).getUTCDay()];

export function BookingPage({ clock }: { clock?: () => Date }) {
  const { current } = useBranch();
  const perms = useMe().data?.permissions ?? [];
  const canWrite = perms.includes("appointments.write");
  const canComplete = perms.includes("appointments.complete");
  const [tick, setTick] = useState(() => (clock ? clock() : new Date()));
  useEffect(() => {
    const id = window.setInterval(() => setTick(clock ? clock() : new Date()), 30_000);
    return () => window.clearInterval(id);
  }, [clock]);
  const today = cairoToday(tick);
  const [day, setDay] = useState(today);
  const [filter, setFilter] = useState<Status | "all">("all");
  // Grid or the compact list, ordered by time (Youssef, 6 Dec). The list is the readable view on a
  // heavy day and the fallback for anyone who would otherwise get eighteen columns.
  const [view, setView] = useState<"grid" | "list">("grid");
  // Which counter's clinics the view draws, kept in the URL: no parameter means "whatever the
  // person's shift says", `counter=all` is the whole branch, `counter=<id>` is one counter. A
  // refresh leaves reception where they were; looking at another counter writes nothing.
  const [params, setParams] = useSearchParams();
  const rawCounter = params.get("counter");
  // Anything but a counter id or "all" is a hand-typed URL, and the day view opens on the default
  // rather than on a refusal.
  const counter = rawCounter === "all" || (rawCounter !== null && /^\d+$/.test(rawCounter))
    ? rawCounter
    : null;
  const setCounter = (value: string | null) => {
    const next = new URLSearchParams(params);
    if (value === null) next.delete("counter");
    else next.set("counter", value);
    setParams(next, { replace: true });
  };
  // The clinic a summary row promised, so the grid can put that column in view instead of opening
  // at whatever sorts first (Main, 6 Dec).
  const [focusClinic, setFocusClinic] = useState<number | null>(null);
  const [booking, setBooking] = useState<SlotValue | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [moveError, setMoveError] = useState("");
  const q = useSchedule(current?.id, day, counter);
  // The grid polls; a failed poll must not blink this banner off and back every minute (audit, 6 Dec).
  const fail = useLoadFailure(q);
  // The day opens on the counter the person is working, not on the whole branch (Youssef, 6 Dec:
  // eighteen columns is unreadable at volume). No counter on their shift means the branch's first
  // counter - never the whole-branch grid. One-shot: the first response arrives with no counter in
  // the URL and carries my_counter_id, so this writes the URL once and then gets out of the way.
  const defaulted = useRef(false);
  useEffect(() => {
    if (defaulted.current || rawCounter !== null) return;
    const data = q.data;
    if (!data) return;
    const open = data.my_counter_id ?? data.counters?.[0]?.id ?? null;
    if (open === null) return;
    defaulted.current = true;
    setCounter(String(open));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rawCounter, q.data]);
  // The live signal: the branch says when something in it moved, and only then does this screen
  // refetch. The sixty-second poll on the query above stays as the net.
  const live = useLiveSignal(current?.id);
  const qc = useQueryClient();
  useEffect(() => {
    if (live.appointments > 0) void qc.invalidateQueries({ queryKey: ["schedule"] });
  }, [live.appointments, qc]);
  const move = useMove(current?.id ?? 0, day, counter);
  const data = q.data;

  // What the columns draw: a cancelled visit is not a chip, so it is not part of the number the
  // day reports either - otherwise كونتر 1 said 143 over columns that add up to 139 (Main, 6 Dec).
  const drawn = (data?.appointments ?? []).filter((a) => a.status !== "cancelled").length;
  const cancelled = (data?.appointments ?? []).length - drawn;
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: data?.appointments.length ?? 0 };
    STATUSES.forEach((s) => (c[s] = 0));
    data?.appointments.forEach((a) => (c[a.status] = (c[a.status] ?? 0) + 1));
    return c;
  }, [data]);
  const late = useMemo(
    () => (day === today ? (data?.appointments ?? []).filter((a) => isLate(a.status, a.start, tick)).sort((a, b) => a.start.localeCompare(b.start)) : []),
    [data, day, today, tick],
  );
  const opened = data?.appointments.find((a) => a.id === open) ?? null;
  // The hours this day is drawn and offered between: the branch's own week for that day.
  const win = useMemo(() => dayWindow(data?.hours ?? null, data?.doctors ?? []), [data]);

  if (!current) return <div className="page" role="status">{t("branch.none")}</div>;

  const onMove = (a: Appointment, doctorId: number, startMin: number, dur: number) => {
    setMoveError("");
    move.mutate(
      { id: a.id, doctor: doctorId, start: cairoIso(day, startMin), end: cairoIso(day, startMin + dur) },
      { onError: (e) => setMoveError(bookingError(e)) },
    );
  };
  const firstDoctor = data?.doctors.find((d) => d.hours) ?? data?.doctors[0];
  // The length a new visit starts on is one the branch books, so the default can be saved as is.
  const branchDurations = data?.durations ?? [];
  const defaultDur = branchDurations.includes(30) ? 30 : (branchDurations[0] ?? 30);

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1 className="page-head__title">
            {t("booking.title")}
            <span className="pill pill--neutral"><Icon name="calendar" /> {weekday(day)} <span className="date">{shortDate(day)}</span></span>
          </h1>
          <div className="page-head__sub">
            {t("shell.branch_label")} {current.name_ar} · {doctorsCount(data?.doctors.length ?? 0)} · {appointmentsCount(drawn)}
            {cancelled > 0 && <> · <span className="num">{cancelled}</span> {t("status.cancelled")}</>}
            {" · "}<span className="num">{data?.waiting_count ?? 0}</span> {t("booking.in_waitlist")}
          </div>
        </div>
        <div className="page-head__actions">
          <div className="segmented" role="group" aria-label={t("booking.nav_days")}>
            <button className="segmented__item" type="button" aria-label={t("booking.prev_day")} onClick={() => setDay(addDays(day, -1))}><Icon name="chevron" /></button>
            <button className={`segmented__item${day === today ? " is-active" : ""}`} type="button" onClick={() => setDay(today)}>{t("booking.today")}</button>
            <button className="segmented__item" type="button" aria-label={t("booking.next_day")} onClick={() => setDay(addDays(day, 1))}><Icon name="chevron" className="flip-rtl" /></button>
          </div>
          <div className="segmented" role="group" aria-label={t("booking.view_switch")}>
            <button
              className={`segmented__item${view === "grid" ? " is-active" : ""}`}
              type="button"
              aria-pressed={view === "grid"}
              onClick={() => setView("grid")}
            >
              {t("booking.view_grid")}
            </button>
            <button
              className={`segmented__item${view === "list" ? " is-active" : ""}`}
              type="button"
              aria-pressed={view === "list"}
              onClick={() => setView("list")}
            >
              {t("booking.view_list")}
            </button>
          </div>
          {canWrite && (
            <button
              className="btn btn--glass"
              type="button"
              disabled={!firstDoctor}
              title={!firstDoctor ? t("booking.no_doctors") : undefined}
              onClick={() => {
                if (!firstDoctor) return;
                const startMin = win.open < 8 * 60
                  ? (firstDoctor.hours ? parseHhmm(firstDoctor.hours.start) : 9 * 60)
                  : win.open;
                setBooking({ doctor: firstDoctor.id, start: startMin, dur: defaultDur });
              }}
            >
              <Icon name="plus" /><span>{t("booking.new")}</span>
            </button>
          )}
        </div>
      </div>

      {data && (data.counters ?? []).length > 0 && (
        // One press per counter, next to كل العيادات: a receptionist books into another counter's
        // clinics without leaving the screen. This only changes what is drawn - the shift keeps
        // the counter it was opened on, and looking at another one writes nothing.
        <div className="counter-bar" role="group" aria-label={t("booking.counters")}>
          <button
            className="filter-chip"
            type="button"
            aria-pressed={data.counter === null}
            onClick={() => setCounter("all")}
          >
            {t("booking.all_clinics")}
          </button>
          {(data.counters ?? []).map((row) => (
            <button
              key={row.id}
              className="filter-chip"
              type="button"
              aria-pressed={data.counter?.id === row.id}
              onClick={() => {
              setFocusClinic(null);
              setCounter(String(row.id));
            }}
            >
              {row.name}
            </button>
          ))}
        </div>
      )}

      <div className="toolbar" role="group" aria-label={t("booking.legend")}>
        <button className="filter-chip" type="button" aria-pressed={filter === "all"} onClick={() => setFilter("all")}>{t("booking.all")} <span className="num">{counts.all}</span></button>
        {STATUSES.map((s) => (
          <button key={s} className="filter-chip" type="button" aria-pressed={filter === s} onClick={() => setFilter(filter === s ? "all" : s)}>
            <span className={`filter-chip__dot dot--${s}`} />{t(`status.${s}` as MessageKey)} <span className="num">{counts[s]}</span>
          </button>
        ))}
      </div>

      {moveError && <div className="err-banner" role="alert" style={{ marginBlockEnd: 8 }}>{moveError}</div>}
      {fail.failed && <div className="err-banner" role="alert">{t("session.loading_error")}</div>}

      <div className="booking">
        {data && view === "list" ? (
          <DayList day={day} appointments={data.appointments} doctors={data.doctors} filter={filter} onOpen={(a) => setOpen(a.id)} />
        ) : data && counter === "all" ? (
          // كل العيادات is a summary now, not eighteen columns: one row per clinic with its count,
          // and a press opens that clinic's counter.
          <ClinicSummary
            data={data}
            onPick={(counterId, clinicId) => {
              setFocusClinic(clinicId);
              setCounter(String(counterId));
            }}
          />
        ) : data ? (
          <DayCalendar
            day={day} doctors={data.doctors} appointments={data.appointments} filter={filter} now={tick}
            isToday={day === today} canEdit={canWrite} window={win}
            onMove={onMove}
            onRefuse={() => setMoveError(t("booking.err.outside_hours"))}
            onBook={(doctor, start) => setBooking({ doctor, start, dur: defaultDur })}
            onOpen={(a) => setOpen(a.id)}
            focusClinic={focusClinic}
          />
        ) : (
          <section className="cal" role="status"><div className="cal__empty">{t("common.loading")}</div></section>
        )}
        <WaitlistPanel failed={fail.failed}
          day={day} branchId={current.id} count={data?.waiting_count ?? 0} waiting={data?.waiting ?? []}
          doctors={data?.doctors ?? []} late={late} canWrite={canWrite} now={tick} onOpen={(a) => setOpen(a.id)} window={win} appointments={data?.appointments ?? []}
        />
      </div>

      {booking && data && (
        <BookingDialog day={day} branchId={current.id} doctors={data.doctors} durations={branchDurations} initial={booking} window={win} appointments={data.appointments} onClose={() => setBooking(null)} />
      )}
      {opened && data && (
        <AppointmentDialog appt={opened} doctors={data.doctors} canWrite={canWrite} canComplete={canComplete} window={win} onClose={() => setOpen(null)} />
      )}
    </>
  );
}
