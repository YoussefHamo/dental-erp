import { useEffect, useState } from "react";

import { Button } from "../../../design-system/Button";
import { ErrorBanner } from "../../../design-system/ErrorBanner";
import { SkeletonBlock } from "../../../design-system/Skeleton";
import { t, weekdayLabel } from "../../../i18n";
import { isoToCairoMinutes, shiftCairoDate, todayCairo, weekdayOfYmd } from "../../../lib/cairo";
import { hasPerm, type UserInfo } from "../../auth/types";
import { AppointmentDrawer } from "../components/AppointmentDrawer";
import { BookingModal } from "../components/BookingModal";
import { DayGrid, type GridMode } from "../components/DayGrid";
import { WaitlistModal } from "../components/WaitlistModal";
import { WaitlistPanel } from "../components/WaitlistPanel";
import { useDaySchedule, useUpdateAppointment } from "../hooks";
import type { AppointmentItem, WaitlistItem } from "../types";

export function AppointmentsPage({ user, branchId }: { user: UserInfo; branchId: number }) {
  const [date, setDate] = useState<string>(() => todayCairo());
  const [mode, setMode] = useState<GridMode>("doctor");
  const [selectedAppt, setSelectedAppt] = useState<AppointmentItem | null>(null);
  const [bookingState, setBookingState] = useState<{
    doctorId: number | null;
    clinicId: number | null;
    minutes?: number;
    editing?: AppointmentItem | null;
    promoting?: WaitlistItem | null;
  } | null>(null);
  const [waitlistModalOpen, setWaitlistModalOpen] = useState(false);

  const canBook = hasPerm(user, "appointments.book");
  const canManageStatus = hasPerm(user, "appointments.manage_status");

  const dayQuery = useDaySchedule(branchId, date);
  const moveMut = useUpdateAppointment(branchId, date);

  useEffect(() => {
    document.title = `${t("navAppointments")} — ${t("appName")}`;
  }, []);

  const dayLabel = weekdayLabel(weekdayOfYmd(date));

  return (
    <div className="page">
      {/* Toolbar */}
      <div className="card toolbar">
        <div className="toolbar-group">
          <Button size="sm" onClick={() => setDate(shiftCairoDate(date, -1))}>
            {t("prevDay")}
          </Button>
          <Button size="sm" onClick={() => setDate(todayCairo())}>
            {t("today")}
          </Button>
          <input
            type="date"
            className="input"
            style={{ width: "auto" }}
            aria-label={t("dateLabel")}
            value={date}
            onChange={(ev) => {
              if (ev.target.value) setDate(ev.target.value);
            }}
          />
          <Button size="sm" onClick={() => setDate(shiftCairoDate(date, 1))}>
            {t("nextDay")}
          </Button>
          <strong style={{ marginInlineStart: "6px" }}>{dayLabel}</strong>
        </div>

        <div className="toolbar-group">
          <div className="segmented" role="group" aria-label={t("navAppointments")}>
            <button
              type="button"
              aria-pressed={mode === "doctor"}
              onClick={() => setMode("doctor")}
            >
              {t("viewByDoctor")}
            </button>
            <button
              type="button"
              aria-pressed={mode === "clinic"}
              onClick={() => setMode("clinic")}
            >
              {t("viewByClinic")}
            </button>
          </div>
          {canBook ? (
            <>
              <Button size="sm" onClick={() => setWaitlistModalOpen(true)}>
                {t("addToWaitlist")}
              </Button>
              <Button
                size="sm"
                variant="primary"
                onClick={() =>
                  setBookingState({ doctorId: null, clinicId: null, editing: null, promoting: null })
                }
              >
                {t("newAppointment")}
              </Button>
            </>
          ) : null}
        </div>
      </div>

      {moveMut.isError ? <ErrorBanner error={moveMut.error} /> : null}

      {/* Four explicit screen states */}
      {dayQuery.isLoading ? (
        <div className="card" style={{ padding: "16px", display: "flex", flexDirection: "column", gap: "10px" }}>
          <SkeletonBlock height={38} />
          <SkeletonBlock height={280} />
        </div>
      ) : dayQuery.isError ? (
        <ErrorBanner error={dayQuery.error} onRetry={() => void dayQuery.refetch()} />
      ) : dayQuery.data ? (
        <div className="schedule-layout">
          <DayGrid
            schedule={dayQuery.data}
            mode={mode}
            canBook={canBook}
            onSelectSlot={({ doctorId, clinicId, startMinutes }) =>
              setBookingState({ doctorId, clinicId, minutes: startMinutes })
            }
            onSelectAppointment={(appt) => setSelectedAppt(appt)}
            onDropReschedule={({ appointmentId, targetDoctorId, targetClinicId, iso }) => {
              const payload: { doctor?: number; clinic?: number | null; starts_at: string } = {
                starts_at: iso,
              };
              if (targetDoctorId !== null) payload.doctor = targetDoctorId;
              if (targetClinicId !== null) payload.clinic = targetClinicId;
              moveMut.mutate({ id: appointmentId, payload });
            }}
          />

          <WaitlistPanel
            branchId={branchId}
            schedule={dayQuery.data}
            canBook={canBook}
            onAddClick={() => setWaitlistModalOpen(true)}
            onPromoteClick={(entry) =>
              setBookingState({
                doctorId: entry.doctor,
                clinicId: null,
                promoting: entry,
              })
            }
          />
        </div>
      ) : null}

      {bookingState && dayQuery.data ? (
        <BookingModal
          branchId={branchId}
          schedule={dayQuery.data}
          initialDoctorId={bookingState.doctorId}
          initialClinicId={bookingState.clinicId}
          initialMinutes={bookingState.minutes}
          editing={bookingState.editing ?? null}
          promoting={bookingState.promoting ?? null}
          onClose={() => setBookingState(null)}
        />
      ) : null}

      {selectedAppt ? (
        <AppointmentDrawer
          branchId={branchId}
          date={date}
          appointment={selectedAppt}
          canBook={canBook}
          canManageStatus={canManageStatus}
          onEdit={() => {
            const appt = selectedAppt;
            setSelectedAppt(null);
            setBookingState({
              doctorId: appt.doctor,
              clinicId: appt.clinic,
              minutes: isoToCairoMinutes(appt.starts_at),
              editing: appt,
            });
          }}
          onClose={() => setSelectedAppt(null)}
        />
      ) : null}

      {waitlistModalOpen && dayQuery.data ? (
        <WaitlistModal
          branchId={branchId}
          schedule={dayQuery.data}
          onClose={() => setWaitlistModalOpen(false)}
        />
      ) : null}
    </div>
  );
}
