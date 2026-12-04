import { t, type MessageKey } from "../../../i18n";
import { usePatientAppointments } from "../../appointments/hooks";
import { cairoDay, cairoMinutes } from "../../appointments/time";
import { useMe } from "../../auth/hooks";
import { isoToDmy } from "../validation";
import type { Patient } from "../types";

const hhmm = (iso: string) => {
  const m = cairoMinutes(iso);
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
};

/** Tab 7 of the file: this patient's visits, newest first. Read only; booking stays on the calendar. */
export function AppointmentsTab({ patient }: { patient: Patient }) {
  const me = useMe().data;
  const allowed = me?.permissions.includes("appointments.read") ?? false;
  // An owner or anyone working across branches needs to see which branch a visit was in.
  const showBranch = (me?.role.all_branches ?? false) || (me?.branches.length ?? 0) > 1;
  const q = usePatientAppointments(patient.id, allowed);
  if (!allowed) return <p className="pt-pad" role="status">{t("pt.appts.denied")}</p>;
  if (q.isPending) return <p className="pt-pad" role="status">{t("common.loading")}</p>;
  if (q.isError) return <p className="pt-pad" role="alert">{t("common.generic_error")}</p>;
  const rows = q.data.results;
  return (
    <div className="pt-body pt-body--scroll pt-body--single">
      <div className="card">
        <div className="card__head"><div className="card__title">{t("pt.appts.title")}</div></div>
        {q.data.count > rows.length && <p className="lock-note" role="alert">{t("pt.appts.more").replace("%s", String(rows.length)).replace("%t", String(q.data.count))}</p>}
        <table className="lines">
          <thead><tr><th>{t("pt.appts.date")}</th><th>{t("pt.appts.time")}</th>{showBranch && <th>{t("pt.appts.branch")}</th>}<th>{t("pt.appts.doctor")}</th><th>{t("pt.appts.reason")}</th><th>{t("booking.status")}</th></tr></thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={showBranch ? 6 : 5} className="muted">{t("pt.appts.empty")}</td></tr>}
            {rows.map((a) => (
              <tr key={a.id}>
                <td><span className="num">{isoToDmy(cairoDay(a.start))}</span></td>
                <td><span className="num ltr">{hhmm(a.start)} - {hhmm(a.end)}</span></td>
                {showBranch && <td><span className="num ltr">{a.branch.code}</span></td>}
                <td>{a.doctor.full_name}</td>
                <td>{a.reason || "—"}</td>
                <td>{t(`status.${a.status}` as MessageKey)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
