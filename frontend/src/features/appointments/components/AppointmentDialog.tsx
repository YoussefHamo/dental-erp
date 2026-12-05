import { useState } from "react";
import { Link } from "react-router-dom";

import { t, type MessageKey } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { clockFromIso, clockText } from "../../../lib/clock";
import { rangeText } from "../../../lib/plural";
import { Field } from "../../patients/components/Field";
import { shortDate } from "../../../lib/format";
import { dmyToIso, formatPhone, isoToDmy, maskDmy } from "../../patients/validation";
import { usePostpone, useSchedule, useStatus } from "../hooks";
import { addDays, cairoDay, cairoMinutes, cairoSpan, dayWindow, type DayWindow } from "../time";
import type { Appointment, DoctorColumn, Status } from "../types";
import { bookingError } from "./errors";
import { Dialog } from "./Dialog";
import { SlotFields, type SlotValue } from "./SlotFields";

// Mirrors TRANSITIONS in apps/appointments/models.py; the server is the authority.
const NEXT: Record<Status, Status[]> = {
  booked: ["confirmed", "arrived", "noshow", "cancelled"],
  confirmed: ["arrived", "noshow", "cancelled"],
  arrived: ["progress", "cancelled"],
  progress: ["done"],
  done: [], noshow: [], cancelled: [], postponed: [],
};
const CLINICAL = new Set<Status>(["progress", "done"]);

export function AppointmentDialog({ appt, doctors, canWrite, canComplete, window, onClose }: { appt: Appointment; doctors: DoctorColumn[]; canWrite: boolean; canComplete: boolean; window?: DayWindow; onClose: () => void }) {
  const status = useStatus();
  // The chart opens for anyone who may read it; the chart tab itself refuses a role that may not.
  const canChart = useMe().data?.permissions.includes("chart.read") ?? false;
  const postpone = usePostpone();
  const [error, setError] = useState("");
  const [postponing, setPostponing] = useState(false);
  const start = cairoMinutes(appt.start);
  const day = cairoDay(appt.start);
  const [date, setDate] = useState(isoToDmy(addDays(day, 1)));
  // Postponing picks a day we have not loaded: ask for that day, so the times offered there are
  // that day's, and a time someone already holds shows as taken.
  const targetDay = dmyToIso(date) ?? addDays(day, 1);
  const target = useSchedule(appt.branch.id, targetDay);
  const targetWindow = dayWindow(target.data?.hours ?? null, target.data?.doctors ?? []);
  // Timestamps, not clock minutes: a visit that ends at midnight must keep its real length.
  const dur = (new Date(appt.end).getTime() - new Date(appt.start).getTime()) / 60000;
  const [slot, setSlot] = useState<SlotValue>({ doctor: appt.doctor.id, start, dur });

  const go = (s: Status) => {
    setError("");
    status.mutate({ id: appt.id, status: s }, { onSuccess: onClose, onError: (e) => setError(bookingError(e)) });
  };
  const allowed = NEXT[appt.status].filter((s) => (CLINICAL.has(s) ? canComplete : canWrite));
  const canPostpone = canWrite && (appt.status === "booked" || appt.status === "confirmed");

  const doPostpone = () => {
    const iso = dmyToIso(date);
    if (!iso) return setError(t("booking.err.bad_date"));
    if (slot.start === null) return setError(t("booking.err.need_time"));
    setError("");
    const span = cairoSpan(iso, slot.start, slot.dur);
    postpone.mutate(
      { id: appt.id, doctor: slot.doctor, start: span.start, end: span.end },
      { onSuccess: onClose, onError: (e) => setError(bookingError(e)) },
    );
  };

  return (
    <Dialog title={t("booking.details")} onClose={onClose}
      footer={postponing ? (
        <>
          <button className="btn btn--glass" type="button" disabled={postpone.isPending || slot.start === null} onClick={doPostpone}>{t("booking.postpone_confirm")}</button>
          <button className="btn btn--secondary" type="button" onClick={() => setPostponing(false)}>{t("common.cancel")}</button>
        </>
      ) : undefined}>
      {error && <div className="err-banner" role="alert">{error}</div>}
      <dl style={{ margin: 0, display: "flex", flexDirection: "column", gap: 8 }}>
        <div className="dlg__kv"><dt>{t("booking.patient")}</dt><dd><Link to={`/patients/${appt.patient.id}`}>{appt.patient.full_name}</Link></dd></div>
        <div className="dlg__kv"><dt>{t("patients.col.file")}</dt><dd className="num">{appt.patient.file_number}</dd></div>
        <div className="dlg__kv"><dt>{t("patients.col.phone")}</dt><dd className="num ltr">{formatPhone(appt.patient.phone)}</dd></div>
        <div className="dlg__kv"><dt>{t("booking.doctor")}</dt><dd>{appt.doctor.full_name}</dd></div>
        <div className="dlg__kv"><dt>{t("booking.date")}</dt><dd className="date">{shortDate(day)}</dd></div>
        <div className="dlg__kv"><dt>{t("booking.time")}</dt><dd className="num">{rangeText(clockText(start), clockFromIso(appt.end))}</dd></div>
        <div className="dlg__kv"><dt>{t("booking.reason")}</dt><dd>{appt.reason || "—"}</dd></div>
        <div className="dlg__kv"><dt>{t("booking.status")}</dt><dd><span className={`pill pill--${appt.status}`}><span className="pill__dot" />{t(`status.${appt.status}` as MessageKey)}</span></dd></div>
      </dl>
      {postponing ? (
        <>
          <p className="pt-hint">{t("booking.postpone_hint")}</p>
          <Field id="pp-date" label={t("booking.new_date")} required>
            <input id="pp-date" className="input input--num" inputMode="numeric" placeholder="dd/mm/yyyy" value={date} onChange={(e) => setDate(maskDmy(e.target.value))} />
          </Field>
          <SlotFields day={targetDay} idp="pp" doctors={doctors} value={slot} onChange={(v) => { setSlot(v); if (v.start !== null) setError(""); }} window={target.data ? targetWindow : window} appointments={target.data?.appointments ?? []} excludeId={appt.id} />
        </>
      ) : (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {allowed.map((s) => (
            <button key={s} type="button" className={s === "cancelled" || s === "noshow" ? "btn btn--danger btn--sm" : "btn btn--soft btn--sm"} disabled={status.isPending} onClick={() => go(s)}>
              {t(`action.${s}` as MessageKey)}
            </button>
          ))}
          {canPostpone && <button type="button" className="btn btn--secondary btn--sm" onClick={() => setPostponing(true)}>{t("action.postponed")}</button>}
          {canChart && (
            // The chart for this visit, carrying the appointment so the entry knows which visit
            // it belongs to (Youssef, 5 Dec).
            <Link
              className="btn btn--glass btn--sm"
              to={`/patients/${appt.patient.id}?tab=chart&appointment=${appt.id}`}
              data-testid="open-chart"
            >
              {t("booking.open_chart")}
            </Link>
          )}
          {allowed.length === 0 && !canPostpone && <span className="caption muted">{t("booking.no_actions")}</span>}
        </div>
      )}
    </Dialog>
  );
}
