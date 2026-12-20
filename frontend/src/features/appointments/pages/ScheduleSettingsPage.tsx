import { useEffect, useState } from "react";

import { Button } from "../../../design-system/Button";
import { EmptyState } from "../../../design-system/EmptyState";
import { ErrorBanner } from "../../../design-system/ErrorBanner";
import { SkeletonBlock } from "../../../design-system/Skeleton";
import { t, weekdayLabel } from "../../../i18n";
import { hasPerm, type UserInfo } from "../../auth/types";
import {
  useBranchSettings,
  useCreateClinic,
  useSaveBranchHours,
  useSaveDoctorSchedule,
  useUpdateClinic,
} from "../hooks";
import type { BranchHoursItem } from "../types";

type SettingsTab = "hours" | "clinics" | "doctors";

const DAY_ORDER = [5, 6, 0, 1, 2, 3, 4]; // Saturday .. Friday

export function ScheduleSettingsPage({ user, branchId }: { user: UserInfo; branchId: number }) {
  const [tab, setTab] = useState<SettingsTab>("hours");
  const [notice, setNotice] = useState<string | null>(null);
  const [newClinicName, setNewClinicName] = useState("");
  const [newClinicOrder, setNewClinicOrder] = useState(1);

  const [docId, setDocId] = useState<number>(0);
  const [docDay, setDocDay] = useState<number>(5);
  const [docClinic, setDocClinic] = useState<number | null>(null);
  const [docStart, setDocStart] = useState("10:00");
  const [docEnd, setDocEnd] = useState("20:00");
  const [docBreakStart, setDocBreakStart] = useState("");
  const [docBreakEnd, setDocBreakEnd] = useState("");

  const canSettings = hasPerm(user, "appointments.settings");
  const settingsQuery = useBranchSettings(branchId);
  const saveHours = useSaveBranchHours(branchId);
  const createClinic = useCreateClinic(branchId);
  const updateClinic = useUpdateClinic(branchId);
  const saveDocSched = useSaveDoctorSchedule(branchId);

  useEffect(() => {
    document.title = `${t("settingsTitle")} — ${t("appName")}`;
  }, []);

  if (!canSettings) {
    return (
      <div className="page">
        <EmptyState title={t("noAccessSettings")} />
      </div>
    );
  }

  const flashSaved = () => {
    setNotice(t("savedNotice"));
    setTimeout(() => setNotice(null), 2500);
  };

  const activeError =
    saveHours.error ?? createClinic.error ?? updateClinic.error ?? saveDocSched.error;

  const data = settingsQuery.data;

  const hoursRow = (row: BranchHoursItem) => {
    const saveRow = (patch: Partial<BranchHoursItem>) => {
      saveHours.mutate(
        {
          weekday: row.weekday,
          is_closed: patch.is_closed ?? row.is_closed,
          open_time: patch.open_time !== undefined ? patch.open_time : (row.open_time ?? "09:00"),
          close_time: patch.close_time !== undefined ? patch.close_time : (row.close_time ?? "23:00"),
        },
        { onSuccess: flashSaved },
      );
    };
    return (
      <tr key={row.weekday}>
        <td><strong>{weekdayLabel(row.weekday)}</strong></td>
        <td>
          <input
            type="checkbox"
            aria-label={`${t("closedLabel")} ${weekdayLabel(row.weekday)}`}
            checked={row.is_closed}
            onChange={(ev) => saveRow({ is_closed: ev.target.checked })}
          />
        </td>
        <td>
          <input
            type="time"
            className="input"
            aria-label={`${t("openTimeLabel")} ${weekdayLabel(row.weekday)}`}
            disabled={row.is_closed}
            defaultValue={row.open_time ? row.open_time.slice(0, 5) : "09:00"}
            onBlur={(ev) => {
              if (!row.is_closed && ev.target.value) saveRow({ open_time: ev.target.value });
            }}
          />
        </td>
        <td>
          <input
            type="time"
            className="input"
            aria-label={`${t("closeTimeLabel")} ${weekdayLabel(row.weekday)}`}
            disabled={row.is_closed}
            defaultValue={row.close_time ? row.close_time.slice(0, 5) : "23:00"}
            onBlur={(ev) => {
              if (!row.is_closed && ev.target.value) saveRow({ close_time: ev.target.value });
            }}
          />
        </td>
      </tr>
    );
  };

  return (
    <div className="page">
      <div className="card" style={{ padding: "16px", display: "flex", flexDirection: "column", gap: "14px" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "8px" }}>
          <h1 style={{ margin: 0, fontSize: "18px" }}>{t("settingsTitle")}</h1>
          {notice ? <span className="status-badge status-arrived">{notice}</span> : null}
        </div>

        <div className="settings-tabs" role="tablist">
          <Button size="sm" variant={tab === "hours" ? "primary" : "ghost"} onClick={() => setTab("hours")}>
            {t("tabHours")}
          </Button>
          <Button size="sm" variant={tab === "clinics" ? "primary" : "ghost"} onClick={() => setTab("clinics")}>
            {t("tabClinics")}
          </Button>
          <Button size="sm" variant={tab === "doctors" ? "primary" : "ghost"} onClick={() => setTab("doctors")}>
            {t("tabDoctors")}
          </Button>
        </div>

        {activeError ? <ErrorBanner error={activeError} /> : null}

        {settingsQuery.isLoading ? (
          <SkeletonBlock height={200} />
        ) : settingsQuery.isError ? (
          <ErrorBanner error={settingsQuery.error} onRetry={() => void settingsQuery.refetch()} />
        ) : data ? (
          tab === "hours" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
              <p className="muted" style={{ margin: 0 }}>{t("midnightHint")}</p>
              <div className="table-wrap">
                <table className="settings-table">
                  <thead>
                    <tr>
                      <th>{t("dayLabel")}</th>
                      <th>{t("closedLabel")}</th>
                      <th>{t("openTimeLabel")}</th>
                      <th>{t("closeTimeLabel")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {DAY_ORDER.map((wd) => {
                      const row = data.branch_hours.find((h) => h.weekday === wd) ?? {
                        weekday: wd,
                        is_closed: false,
                        open_time: null,
                        close_time: null,
                      };
                      return hoursRow(row);
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          ) : tab === "clinics" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "14px" }}>
              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "flex-end" }}>
                <div className="field" style={{ flex: "1 1 200px" }}>
                  <label htmlFor="new-clinic-name">{t("clinicNameLabel")}</label>
                  <input
                    id="new-clinic-name"
                    className="input"
                    value={newClinicName}
                    onChange={(ev) => setNewClinicName(ev.target.value)}
                  />
                </div>
                <div className="field" style={{ width: "100px" }}>
                  <label htmlFor="new-clinic-order">{t("clinicOrderLabel")}</label>
                  <input
                    id="new-clinic-order"
                    type="number"
                    min={0}
                    className="input"
                    value={newClinicOrder}
                    onChange={(ev) => setNewClinicOrder(Number(ev.target.value))}
                  />
                </div>
                <Button
                  variant="primary"
                  disabled={createClinic.isPending || !newClinicName.trim()}
                  onClick={() =>
                    createClinic.mutate(
                      { name: newClinicName.trim(), display_order: newClinicOrder, is_active: true },
                      {
                        onSuccess: () => {
                          setNewClinicName("");
                          setNewClinicOrder((n) => n + 1);
                          flashSaved();
                        },
                      },
                    )
                  }
                >
                  {t("addClinicBtn")}
                </Button>
              </div>

              <div className="table-wrap">
                <table className="settings-table">
                  <thead>
                    <tr>
                      <th>{t("clinicNameLabel")}</th>
                      <th>{t("clinicOrderLabel")}</th>
                      <th>{t("clinicActiveLabel")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.clinics.map((c) => (
                      <tr key={c.id}>
                        <td><strong>{c.name}</strong></td>
                        <td>{c.display_order}</td>
                        <td>
                          <input
                            type="checkbox"
                            aria-label={`${t("clinicActiveLabel")} ${c.name}`}
                            checked={c.is_active}
                            onChange={(ev) =>
                              updateClinic.mutate(
                                {
                                  clinicId: c.id,
                                  payload: {
                                    name: c.name,
                                    display_order: c.display_order,
                                    is_active: ev.target.checked,
                                  },
                                },
                                { onSuccess: flashSaved },
                              )
                            }
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
              <div className="card" style={{ padding: "12px", background: "var(--color-surface-subtle)", display: "flex", flexDirection: "column", gap: "10px" }}>
                <div className="form-row-2">
                  <div className="field">
                    <label htmlFor="sd-doc">{t("doctorLabel")}</label>
                    <select
                      id="sd-doc"
                      className="select"
                      value={docId || data.doctors[0]?.id || ""}
                      onChange={(ev) => setDocId(Number(ev.target.value))}
                    >
                      {data.doctors.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.full_name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="sd-day">{t("dayLabel")}</label>
                    <select
                      id="sd-day"
                      className="select"
                      value={docDay}
                      onChange={(ev) => setDocDay(Number(ev.target.value))}
                    >
                      {DAY_ORDER.map((wd) => (
                        <option key={wd} value={wd}>
                          {weekdayLabel(wd)}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="sd-start">{t("startWorkLabel")}</label>
                    <input id="sd-start" type="time" className="input" value={docStart} onChange={(ev) => setDocStart(ev.target.value)} />
                  </div>
                  <div className="field">
                    <label htmlFor="sd-end">{t("endWorkLabel")}</label>
                    <input id="sd-end" type="time" className="input" value={docEnd} onChange={(ev) => setDocEnd(ev.target.value)} />
                  </div>
                  <div className="field">
                    <label htmlFor="sd-bs">{t("breakStartLabel")}</label>
                    <input id="sd-bs" type="time" className="input" value={docBreakStart} onChange={(ev) => setDocBreakStart(ev.target.value)} />
                  </div>
                  <div className="field">
                    <label htmlFor="sd-be">{t("breakEndLabel")}</label>
                    <input id="sd-be" type="time" className="input" value={docBreakEnd} onChange={(ev) => setDocBreakEnd(ev.target.value)} />
                  </div>
                </div>
                <div className="field">
                  <label htmlFor="sd-clinic">{t("clinicLabel")}</label>
                  <select
                    id="sd-clinic"
                    className="select"
                    value={docClinic ?? ""}
                    onChange={(ev) => setDocClinic(ev.target.value ? Number(ev.target.value) : null)}
                  >
                    <option value="">{t("noClinicOption")}</option>
                    {data.clinics.filter((c) => c.is_active).map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <Button
                    variant="primary"
                    disabled={saveDocSched.isPending || !(docId || data.doctors[0]?.id)}
                    onClick={() =>
                      saveDocSched.mutate(
                        {
                          doctor: docId || data.doctors[0]?.id || 0,
                          weekday: docDay,
                          clinic: docClinic,
                          start_time: docStart,
                          end_time: docEnd,
                          break_start: docBreakStart || null,
                          break_end: docBreakEnd || null,
                        },
                        { onSuccess: flashSaved },
                      )
                    }
                  >
                    {t("save")}
                  </Button>
                </div>
              </div>

              <div className="table-wrap">
                <table className="settings-table">
                  <thead>
                    <tr>
                      <th>{t("doctorLabel")}</th>
                      <th>{t("dayLabel")}</th>
                      <th>{t("clinicLabel")}</th>
                      <th>{t("startWorkLabel")}</th>
                      <th>{t("endWorkLabel")}</th>
                      <th>{t("doctorBreak")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.doctor_schedules.map((s) => (
                      <tr key={s.id}>
                        <td><strong>{s.doctor_name}</strong></td>
                        <td>{weekdayLabel(s.weekday)}</td>
                        <td>{s.clinic_name ?? "-"}</td>
                        <td className="bidi-ltr">{s.start_time.slice(0, 5)}</td>
                        <td className="bidi-ltr">{s.end_time.slice(0, 5)}</td>
                        <td className="bidi-ltr">
                          {s.break_start && s.break_end
                            ? `${s.break_start.slice(0, 5)} - ${s.break_end.slice(0, 5)}`
                            : "-"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )
        ) : null}
      </div>
    </div>
  );
}
