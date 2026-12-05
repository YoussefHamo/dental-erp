import { useEffect, useRef, useState } from "react";

import { t } from "../../../i18n";
import { clockText, hourText } from "../../../lib/clock";
import { appointmentsCount, minutesText, percentText, rangeText } from "../../../lib/plural";
import { cairoMinutes, DAY_END, DAY_START, fitsHours, hhmm, isLate, parseHhmm, resizeDuration, slotAt, snapStart, STEP } from "../time";
import type { Appointment, DoctorColumn, Status } from "../types";

interface Props {
  day: string;
  doctors: DoctorColumn[];
  appointments: Appointment[];
  filter: Status | "all";
  now: Date;
  isToday: boolean;
  canEdit: boolean;
  /** The lengths this branch books; a drag snaps to one of them. */
  durations?: number[];
  onMove: (a: Appointment, doctorId: number, startMin: number, durMin: number) => void;
  /** A drop the doctor's hours rule out; the page says why. */
  onRefuse?: () => void;
  onBook: (doctorId: number, startMin: number) => void;
  onOpen: (a: Appointment) => void;
}

interface Drag {
  id: number; mode: "move" | "resize"; x0: number; y0: number; grabY: number;
  name: string; doc0: number; start0: number; dur0: number; started: boolean;
}
interface Ghost { doctor: number; start: number; dur: number; x: number; y: number; name: string }

const MOVABLE = new Set<Status>(["booked", "confirmed"]);
const initials = (name: string) => name.replace(/^د\.\s*/, "").split(/\s+/).slice(0, 2).map((w) => w[0]).join("");

function closedBands(h: DoctorColumn["hours"]): { from: number; len: number }[] {
  if (!h) return [];
  const bands: { from: number; len: number }[] = [];
  const s = parseHhmm(h.start), e = parseHhmm(h.end);
  const push = (a: number, b: number) => b > a && bands.push({ from: (a - DAY_START) / STEP, len: (b - a) / STEP });
  push(DAY_START, Math.max(s, DAY_START));
  if (h.break_start && h.break_end) push(parseHhmm(h.break_start), parseHhmm(h.break_end));
  push(Math.min(e, DAY_END), DAY_END);
  return bands;
}

export function DayCalendar({ doctors, appointments, filter, now, isToday, canEdit, durations, onMove, onRefuse, onBook, onOpen }: Props) {
  const cols = useRef<(HTMLDivElement | null)[]>([]);
  const drag = useRef<Drag | null>(null);
  const suppressClick = useRef(false);
  const [ghost, setGhost] = useState<Ghost | null>(null);
  const [dragId, setDragId] = useState<number | null>(null);
  const live = useRef({ doctors, appointments, durations, onMove, onRefuse, onOpen });
  useEffect(() => {
    live.current = { doctors, appointments, durations, onMove, onRefuse, onOpen };
  });

  useEffect(() => () => void (drag.current = null), []);

  const colAt = (x: number): number => {
    const rects = cols.current.map((c) => c?.getBoundingClientRect());
    const hit = rects.findIndex((r) => r && x >= r.left && x < r.right);
    if (hit >= 0) return hit;
    // outside every column: the nearest one, so a drag never loses its target
    let best = 0, dist = Infinity;
    rects.forEach((r, i) => {
      if (!r) return;
      const d = Math.min(Math.abs(x - r.left), Math.abs(x - r.right));
      if (d < dist) { dist = d; best = i; }
    });
    return best;
  };

  const compute = (d: Drag, e: PointerEvent): Ghost | null => {
    const idx = d.mode === "move" ? colAt(e.clientX) : live.current.doctors.findIndex((x) => x.id === d.doc0);
    const col = cols.current[idx];
    const doc = live.current.doctors[idx];
    if (!col || !doc) return null;
    const rect = col.getBoundingClientRect();
    if (d.mode === "move") {
      return { doctor: doc.id, start: snapStart(e.clientY - rect.top - d.grabY, rect.height, d.dur0), dur: d.dur0, x: e.clientX, y: e.clientY, name: d.name };
    }
    return { doctor: doc.id, start: d.start0, dur: resizeDuration(e.clientY - rect.top, rect.height, d.start0, live.current.durations), x: e.clientX, y: e.clientY, name: d.name };
  };

  const begin = (e: React.PointerEvent, a: Appointment, mode: "move" | "resize") => {
    if (!canEdit || !MOVABLE.has(a.status) || e.button !== 0) return;
    const start0 = cairoMinutes(a.start);
    const dur0 = cairoMinutes(a.end) - start0;
    const block = (e.currentTarget as HTMLElement).closest(".appt") as HTMLElement;
    const top = block.getBoundingClientRect().top;
    const d: Drag = { id: a.id, mode, x0: e.clientX, y0: e.clientY, grabY: e.clientY - top, name: a.patient.full_name, doc0: a.doctor.id, start0, dur0, started: false };
    drag.current = d;
    e.stopPropagation();

    const move = (ev: PointerEvent) => {
      if (!d.started && Math.hypot(ev.clientX - d.x0, ev.clientY - d.y0) < 4) return;
      d.started = true;
      setDragId(d.id);
      setGhost(compute(d, ev));
    };
    const finish = (ev: PointerEvent, cancelled: boolean) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      drag.current = null;
      setDragId(null);
      setGhost(null);
      if (cancelled) return;
      if (!d.started) {
        const appt = live.current.appointments.find((x) => x.id === d.id);
        if (appt) live.current.onOpen(appt);
        return;
      }
      suppressClick.current = true;
      window.setTimeout(() => (suppressClick.current = false), 0);
      const g = compute(d, ev);
      const appt = live.current.appointments.find((x) => x.id === d.id);
      if (g && appt && (g.doctor !== d.doc0 || g.start !== d.start0 || g.dur !== d.dur0)) {
        const col = live.current.doctors.find((x) => x.id === g.doctor);
        if (!fitsHours(col?.hours ?? null, g.start, g.start + g.dur)) live.current.onRefuse?.();
        else live.current.onMove(appt, g.doctor, g.start, g.dur);
      }
    };
    const up = (ev: PointerEvent) => finish(ev, false);
    const cancel = (ev: PointerEvent) => finish(ev, true);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
  };

  const nowCairo = cairoMinutes(now.toISOString());
  const hours = Array.from({ length: 15 }, (_, i) => 9 + i);
  const style = { "--cols": Math.max(doctors.length, 1) } as React.CSSProperties;

  return (
    <section className="cal" aria-label={t("booking.day_view")} style={style}>
      <div className="cal__head">
        <div className="cal__head-gutter">{t("booking.time")}</div>
        {doctors.map((d) => {
          const mine = appointments.filter((a) => a.doctor.id === d.id && a.status !== "cancelled");
          const mins = mine.reduce((s, a) => s + cairoMinutes(a.end) - cairoMinutes(a.start), 0);
          const open = d.hours ? parseHhmm(d.hours.end) - parseHhmm(d.hours.start) - (d.hours.break_start && d.hours.break_end ? parseHhmm(d.hours.break_end) - parseHhmm(d.hours.break_start) : 0) : 0;
          const pct = open > 0 ? Math.round((mins / open) * 100) : 0;
          return (
            <div className="doc-head" key={d.id}>
              <div className="doc-head__top">
                <span className="avatar avatar--sm">{initials(d.full_name)}</span>
                <div className="doc-head__id">
                  <div className="doc-head__name">{d.full_name}</div>
                  <div className="doc-head__spec">
                    {d.hours
                      ? `${t("booking.clinic")} ${d.hours.clinic_number ?? "-"} · ${rangeText(clockText(parseHhmm(d.hours.start)), clockText(parseHhmm(d.hours.end)))}`
                      : t("booking.day_off")}
                  </div>
                </div>
              </div>
              <div className="doc-head__stats">
                <span>{appointmentsCount(mine.length)}</span>
                <span className="doc-head__bar"><i className={pct >= 70 ? "is-full" : ""} style={{ "--fill": `${Math.min(pct, 100)}%` } as React.CSSProperties} /></span>
                <span title={t("booking.occupancy")}>{t("booking.occupancy_short")} {percentText(pct)}</span>
              </div>
            </div>
          );
        })}
      </div>
      {ghost && (
        <div className="appt-ghost" style={{ left: ghost.x, top: ghost.y }}>
          <span className="num">{rangeText(clockText(ghost.start), clockText(ghost.start + ghost.dur))}</span>
          <span>{ghost.name}</span>
        </div>
      )}
      <div className="cal__body scroll-area" data-testid="cal-body">
        <div className="cal__gutter">
          {hours.map((h) => (
            <div key={h} className={`hour-label${h === 9 ? " hour-label--first" : ""}${h === 23 ? " hour-label--last" : ""}`} style={{ "--h": h - 9 } as React.CSSProperties}>
              {hourText(h * 60)}
            </div>
          ))}
        </div>
        {doctors.length === 0 && <div className="cal__empty">{t("booking.no_doctors")}</div>}
        {doctors.map((d, i) => (
          <div
            key={d.id}
            ref={(el) => void (cols.current[i] = el)}
            className={`cal__col${d.hours ? "" : " cal__col--closed"}`}
            data-doctor={d.id}
            data-testid={`col-${d.id}`}
            role="presentation"
            onClick={(e) => {
              if (e.target !== e.currentTarget || suppressClick.current || !canEdit || !d.hours) return;
              const rect = e.currentTarget.getBoundingClientRect();
              onBook(d.id, slotAt(e.clientY - rect.top, rect.height));
            }}
          >
            {closedBands(d.hours).map((b, k) => (
              <div key={k} className="cal__closed" style={{ "--from": b.from, "--len": b.len } as React.CSSProperties} />
            ))}
            {appointments
              .filter((a) => a.doctor.id === d.id && (filter === "all" || a.status === filter))
              .map((a) => {
                const s = cairoMinutes(a.start);
                const len = cairoMinutes(a.end) - s;
                const span = len / STEP;
                const late = isToday && isLate(a.status, a.start, now);
                const movable = canEdit && MOVABLE.has(a.status);
                return (
                  <div
                    key={a.id}
                    className={`appt appt--${a.status}${span <= 1 ? " appt--xs" : ""}${late ? " appt--late" : ""}${dragId === a.id ? " is-dragging" : ""}`}
                    style={{ "--start": (s - DAY_START) / STEP, "--span": span, cursor: movable ? "grab" : "pointer" } as React.CSSProperties}
                    data-id={a.id}
                    tabIndex={0}
                    role="button"
                    aria-label={`${a.patient.full_name} — ${clockText(s)} — ${a.reason || ""} — ${t(`status.${a.status}`)}${late ? ` — ${t("booking.late")}` : ""}`}
                    onPointerDown={(e) => begin(e, a, "move")}
                    onClick={() => { if (!movable) onOpen(a); }}
                    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(a); } }}
                  >
                    <div className="appt__top">
                      <span className="appt__time">{clockText(s)}</span>
                      <span className="appt__name">{a.patient.full_name}</span>
                    </div>
                    <div className="appt__proc">
                      {a.reason ? `${a.reason} · ` : ""}{minutesText(len)}
                      {late && <> · <span className="appt__late">{t("booking.late")}</span></>}
                    </div>
                    {movable && (
                      <span className="appt__resize" data-testid={`resize-${a.id}`} onPointerDown={(e) => begin(e, a, "resize")} />
                    )}
                  </div>
                );
              })}
            {ghost && ghost.doctor === d.id && (
              <div
                className="drop-zone"
                data-testid="ghost"
                data-start={hhmm(ghost.start)}
                data-dur={ghost.dur}
                style={{ "--start": (ghost.start - DAY_START) / STEP, "--span": ghost.dur / STEP } as React.CSSProperties}
              />
            )}
          </div>
        ))}
        {isToday && nowCairo >= DAY_START && nowCairo <= DAY_END && (
          <div className="now-line" style={{ "--now": (nowCairo - DAY_START) / STEP, zIndex: 6 } as React.CSSProperties}>
            <span className="now-flag">{clockText(nowCairo)}</span>
          </div>
        )}
      </div>
    </section>
  );
}
