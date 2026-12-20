import { Button } from "../../../design-system/Button";
import { ErrorBanner } from "../../../design-system/ErrorBanner";
import { t } from "../../../i18n";
import { useRemoveWaitlist } from "../hooks";
import type { DaySchedule, WaitlistItem } from "../types";

interface WaitlistPanelProps {
  branchId: number;
  schedule: DaySchedule;
  canBook: boolean;
  onAddClick: () => void;
  onPromoteClick: (entry: WaitlistItem) => void;
}

function whatsappHref(entry: WaitlistItem, branchName: string, date: string): string {
  const digits = entry.patient_phone.replace(/[^\d]/g, "");
  const msg = encodeURIComponent(
    t("whatsappMessage", { name: entry.patient_name, branch: branchName, date }),
  );
  return `https://wa.me/${digits}?text=${msg}`;
}

export function WaitlistPanel({
  branchId,
  schedule,
  canBook,
  onAddClick,
  onPromoteClick,
}: WaitlistPanelProps) {
  const removeMut = useRemoveWaitlist(branchId, schedule.date);

  return (
    <aside className="card waitlist-panel" aria-label={t("waitlistTitle")}>
      <div className="waitlist-head">
        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          <h2>{t("waitlistTitle")}</h2>
          {schedule.freed_slots_count > 0 ? (
            <span className="red-badge" title={t("freedSlots")}>
              {schedule.freed_slots_count} {t("freedSlots")}
            </span>
          ) : null}
        </div>
        {canBook ? (
          <Button size="sm" variant="primary" onClick={onAddClick}>
            {t("add")}
          </Button>
        ) : null}
      </div>

      {removeMut.isError ? <ErrorBanner error={removeMut.error} /> : null}

      {schedule.waitlist.length === 0 ? (
        <p className="muted" style={{ margin: 0 }}>
          {t("waitlistEmpty")}
        </p>
      ) : (
        schedule.waitlist.map((entry) => (
          <div key={entry.id} className="waitlist-card">
            <div className="waitlist-row">
              <span className="waitlist-pos">{entry.position}</span>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontWeight: 700, fontSize: "13px" }}>{entry.patient_name}</div>
                <div className="small muted">
                  {entry.doctor_name ?? t("waitlistAnyDoctor")} · {entry.duration_minutes}{" "}
                  {t("minutesUnit")}
                </div>
              </div>
            </div>
            {entry.notes ? <div className="small muted">{entry.notes}</div> : null}
            <div className="waitlist-actions">
              {canBook ? (
                <Button size="sm" variant="primary" onClick={() => onPromoteClick(entry)}>
                  {t("waitlistPromote")}
                </Button>
              ) : null}
              <a
                className="btn btn-sm btn-secondary"
                href={whatsappHref(entry, schedule.branch.name_ar, schedule.date)}
                target="_blank"
                rel="noreferrer"
                style={{ textDecoration: "none" }}
              >
                {t("waitlistWhatsapp")}
              </a>
              {canBook ? (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={removeMut.isPending}
                  onClick={() => removeMut.mutate(entry.id)}
                >
                  {t("waitlistRemove")}
                </Button>
              ) : null}
            </div>
          </div>
        ))
      )}
    </aside>
  );
}
