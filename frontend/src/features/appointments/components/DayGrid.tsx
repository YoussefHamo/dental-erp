import { useState } from "react";

import { EmptyState } from "../../../design-system/EmptyState";
import { StatusBadge } from "../../../design-system/StatusBadge";
import { t } from "../../../i18n";
import {
  buildDaySlots,
  formatMinutes12h,
  isoToCairoMinutes,
  timeStringToMinutes,
} from "../../../lib/cairo";
import type { AppointmentItem, DaySchedule } from "../types";

export type GridMode = "doctor" | "clinic";

const SLOT_PX = 36;

interface DayGridProps {
  schedule: DaySchedule;
  mode: GridMode;
  canBook: boolean;
  onSelectSlot: (params: {
    doctorId: number | null;
    clinicId: number | null;
    startMinutes: number;
    iso: string;
  }) => void;
  onSelectAppointment: (appt: AppointmentItem) => void;
  onDropReschedule: (params: {
    appointmentId: number;
    targetDoctorId: number | null;
    targetClinicId: number | null;
    iso: string;
  }) => void;
}

export function DayGrid({
  schedule,
  mode,
  canBook,
  onSelectSlot,
  onSelectAppointment,
  onDropReschedule,
}: DayGridProps) {
  const [dragApptId, setDragApptId] = useState<number | null>(null);
  const [overKey, setOverKey] = useState<string | null>(null);

  const bh = schedule.branch_hours;
  if (bh?.is_closed) {
    return <EmptyState title={t("branchClosedTitle")} hint={t("branchClosedHint")} />;
  }

  const openMin = bh?.open_time ? timeStringToMinutes(bh.open_time, false) : 0;
  const closeMin = bh?.close_time ? timeStringToMinutes(bh.close_time, true) : 1440;
  const slots = buildDaySlots(openMin, closeMin, schedule.date);

  const columns =
    mode === "doctor"
      ? schedule.doctors.map((d) => ({
          key: `doc-${d.id}`,
          id: d.id,
          title: d.full_name,
          subtitle: d.schedule
            ? `${formatMinutes12h(timeStringToMinutes(d.schedule.start_time))} - ${formatMinutes12h(
                timeStringToMinutes(d.schedule.end_time, true),
              )}${d.schedule.clinic_name ? ` · ${d.schedule.clinic_name}` : ""}`
            : "",
          schedule: d.schedule,
        }))
      : schedule.clinics.map((c) => ({
          key: `cl-${c.id}`,
          id: c.id,
          title: c.name,
          subtitle: "",
          schedule: null,
        }));

  if (columns.length === 0) {
    return <EmptyState title={t("noColumnsTitle")} hint={t("noColumnsHint")} />;
  }

  const slotIndexByIso = new Map<string, number>();
  slots.forEach((s, idx) => slotIndexByIso.set(s.iso, idx));

  const slotIndexByMin = new Map<number, number>();
  slots.forEach((s, idx) => {
    if (!slotIndexByMin.has(s.minutes)) slotIndexByMin.set(s.minutes, idx);
  });

  const isOffHour = (colSched: (typeof columns)[number]["schedule"], minutes: number): boolean => {
    if (!colSched) return false;
    const st = timeStringToMinutes(colSched.start_time, false);
    const et = timeStringToMinutes(colSched.end_time, true);
    if (minutes < st || minutes >= et) return true;
    if (colSched.break_start && colSched.break_end) {
      const bs = timeStringToMinutes(colSched.break_start, false);
      const be = timeStringToMinutes(colSched.break_end, false);
      if (minutes >= bs && minutes < be) return true;
    }
    return false;
  };

  const gridTemplate = `78px repeat(${columns.length}, minmax(170px, 1fr))`;

  return (
    <div className="card grid-scroll" aria-label={t("navAppointments")}>
      <div className="day-grid-table" style={{ gridTemplateColumns: gridTemplate }}>
        {/* Header Row */}
        <div className="grid-header-row">
          <div className="grid-corner">{t("timeColumn")}</div>
          {columns.map((col) => (
            <div key={col.key} className="grid-col-head">
              <div>{col.title}</div>
              {col.subtitle ? <span className="grid-col-sub">{col.subtitle}</span> : null}
            </div>
          ))}
        </div>

        {/* Time Rail */}
        <div className="grid-body">
          {slots.map((slot) => (
            <div
              key={slot.iso}
              className={`time-rail-cell${slot.minutes % 60 === 0 ? " hour-mark" : ""}`}
            >
              {slot.minutes % 30 === 0 ? slot.label : ""}
            </div>
          ))}
        </div>

        {/* Columns */}
        {columns.map((col) => {
          const colAppts = schedule.appointments.filter((a) =>
            mode === "doctor" ? a.doctor === col.id : a.clinic === col.id,
          );
          return (
            <div key={col.key} className="grid-col-track">
              {slots.map((slot) => {
                const off = isOffHour(col.schedule, slot.minutes);
                const cellKey = `${col.key}-${slot.iso}`;
                const isOver = overKey === cellKey;
                const docId =
                  mode === "doctor" ? col.id : (schedule.doctors[0]?.id ?? null);
                const clId = mode === "clinic" ? col.id : (col.schedule?.clinic ?? null);

                return (
                  <button
                    key={slot.iso}
                    type="button"
                    disabled={!canBook || off}
                    className={`slot-cell${slot.minutes % 60 === 0 ? " hour-mark" : ""}${
                      off ? " off-hours" : ""
                    }${isOver ? " drag-over" : ""}`}
                    aria-label={`${col.title} ${slot.label}${off ? ` (${t("doctorBreak")})` : ""}`}
                    onClick={() =>
                      onSelectSlot({
                        doctorId: docId,
                        clinicId: clId,
                        startMinutes: slot.minutes,
                        iso: slot.iso,
                      })
                    }
                    onDragOver={(ev) => {
                      if (!canBook || off || dragApptId === null) return;
                      ev.preventDefault();
                      if (overKey !== cellKey) setOverKey(cellKey);
                    }}
                    onDragLeave={() => {
                      if (overKey === cellKey) setOverKey(null);
                    }}
                    onDrop={(ev) => {
                      ev.preventDefault();
                      const raw = ev.dataTransfer.getData("text/plain");
                      const id = dragApptId ?? Number(raw);
                      setDragApptId(null);
                      setOverKey(null);
                      if (!id || off || !canBook) return;
                      onDropReschedule({
                        appointmentId: id,
                        targetDoctorId: mode === "doctor" ? col.id : null,
                        targetClinicId: mode === "clinic" ? col.id : null,
                        iso: slot.iso,
                      });
                    }}
                  />
                );
              })}

              {/* Positioned appointment cards */}
              {colAppts.map((appt) => {
                const startIso = new Date(appt.starts_at).toISOString();
                const startMin = isoToCairoMinutes(appt.starts_at);
                const idx = slotIndexByIso.get(startIso) ?? slotIndexByMin.get(startMin) ?? 0;
                const heightPx = Math.max(SLOT_PX - 2, (appt.duration_minutes / 15) * SLOT_PX - 3);
                const topPx = idx * SLOT_PX + 1;
                const isReleased = appt.status === "cancelled" || appt.status === "postponed";

                return (
                  <button
                    key={appt.id}
                    type="button"
                    draggable={canBook && !isReleased}
                    className={`appt-block status-${appt.status}`}
                    style={{
                      top: `${topPx}px`,
                      height: `${heightPx}px`,
                      opacity: isReleased ? 0.65 : 1,
                    }}
                    onDragStart={(ev) => {
                      setDragApptId(appt.id);
                      ev.dataTransfer.setData("text/plain", String(appt.id));
                      ev.dataTransfer.effectAllowed = "move";
                    }}
                    onDragEnd={() => {
                      setDragApptId(null);
                      setOverKey(null);
                    }}
                    onClick={() => onSelectAppointment(appt)}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "4px", width: "100%" }}>
                      <span className="appt-title">{appt.patient_name}</span>
                      <StatusBadge status={appt.status} />
                    </div>
                    <span className="appt-meta">
                      {formatMinutes12h(startMin)} · {appt.duration_minutes} {t("minutesUnit")}
                      {mode === "doctor" && appt.clinic_name ? ` · ${appt.clinic_name}` : ""}
                      {mode === "clinic" ? ` · ${appt.doctor_name}` : ""}
                    </span>
                  </button>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}
