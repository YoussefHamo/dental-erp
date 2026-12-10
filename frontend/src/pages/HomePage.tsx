import { useEffect, useState, type ReactNode } from "react";

import { Icon } from "../design-system/Icon";
import { useMe } from "../features/auth/hooks";
import { ScopeChoice } from "../features/home/ScopeChoice";
import { useBranch } from "../features/shell/branchContext";
import { useHome } from "../features/home/hooks";
import { Link } from "react-router-dom";
import type { Home, HomeAppointment, HomeApprovals } from "../features/home/types";
import { STATUSES, type Status } from "../features/appointments/types";
import { ar } from "../i18n/ar";
import { addDays, cairoToday, isLate } from "../features/appointments/time";
import { formatEgp } from "../features/billing/money";
import { t, type MessageKey } from "../i18n";
import { clockFromIso } from "../lib/clock";
import { formatLongDate } from "../lib/format";
import { appointmentsCount, invoicesCount } from "../lib/plural";
import { LoadError } from "../design-system/LoadError";
import { useLoadFailure } from "../design-system/useLoadFailure";

/** The day on the centre's clock, as a date the long formatter can print. Noon keeps a day from
 *  sliding backwards through a timezone conversion. */
const longDay = (day: string) => formatLongDate(new Date(`${day}T12:00:00Z`));

function StatusPill({ status }: { status: Status }) {
  return (
    <span className={`pill pill--${status}`}>
      <span className="pill__dot" />
      {t(`status.${status}` as MessageKey)}
    </span>
  );
}

function Stat({
  icon,
  label,
  value,
  unit,
  sub,
  tone,
}: {
  icon: string;
  label: string;
  value: string;
  unit?: string;
  sub?: ReactNode;
  tone?: "danger";
}) {
  return (
    <div className={`card home-stat${tone ? ` home-stat--${tone}` : ""}`}>
      <div className="home-stat__label">
        <Icon name={icon} />
        {label}
      </div>
      <div className="home-stat__value">
        <span className="num">{value}</span>
        {unit && <small className="caption muted"> {unit}</small>}
      </div>
      {sub && <div className="home-stat__sub">{sub}</div>}
    </div>
  );
}

function StatusCard({ counts }: { counts: Record<string, number> }) {
  // Every key the server sent gets a chip, the eight named statuses first. A status the legend
  // does not know is still shown: nothing may vanish from the day's total.
  const extra = Object.keys(counts).filter((k) => !(STATUSES as readonly string[]).includes(k));
  const keys = [...STATUSES, ...extra];
  const label = (k: string) => (ar as Record<string, string>)[`status.${k}`] ?? k;
  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">
          <Icon name="grid" />
          {t("home.by_status")}
        </div>
      </div>
      <div className="card__body home__statuses">
        {keys.map((k) => (
          <div className="home__status" key={k}>
            <span className={`pill pill--${k}`}>
              <span className="pill__dot" />
              {label(k)}
            </span>
            <span className="num home__status-n">{counts[k] ?? 0}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function NextCard({ rows, doctor }: { rows: HomeAppointment[]; doctor: boolean }) {
  return (
    <div className="card home-list">
      <div className="card__head">
        <div className="card__title">
          <Icon name="clock" />
          {t("home.next")}
        </div>
      </div>
      {rows.length ? (
        <div className="card__body card__body--flush">
          <table className="table table--compact">
            <thead>
              <tr>
                <th>{t("booking.time")}</th>
                <th>{t("patients.col.name")}</th>
                {doctor && <th>{t("booking.doctor")}</th>}
                <th>{t("booking.status")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="cell-num">{clockFromIso(r.start)}</td>
                  <td>{r.patient.full_name}</td>
                  {doctor && <td>{r.doctor.full_name}</td>}
                  <td>
                    <StatusPill status={r.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="card__body">
          <p className="muted">{t("home.none_next")}</p>
        </div>
      )}
    </div>
  );
}

function BranchCard({ data }: { data: Home }) {
  const money = data.money !== null;
  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">
          <Icon name="box" />
          {t("home.branches")}
        </div>
      </div>
      <div className="card__body card__body--flush">
        <table className="table table--compact">
          <thead>
            <tr>
              <th>{t("home.col.branch")}</th>
              {data.appointments && <th>{t("home.col.appointments")}</th>}
              {money && <th>{t("home.col.collected")}</th>}
            </tr>
          </thead>
          <tbody>
            {data.branches.map((b) => (
              <tr key={b.id}>
                <td>{b.name_ar}</td>
                {data.appointments && <td className="cell-num">{b.appointments}</td>}
                {money && (
                  <td className="cell-num">
                    {b.collected ? (
                      <>
                        {formatEgp(b.collected)} <small className="caption muted">{t("money.egp")}</small>
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function TeamHome({ data }: { data: Home }) {
  const a = data.appointments;
  const m = data.money;
  const patients = a?.patients ?? null;
  return (
    <div className="home">
      <div className="home__stats">
        {a && (
          <Stat
            icon="calendar"
            label={t("home.kpi.appointments")}
            value={String(a.total)}
            sub={`${appointmentsCount(a.pending)} ${t("home.kpi.pending")}`}
          />
        )}
        {m && (
          <Stat
            icon="wallet"
            label={t("home.kpi.collected")}
            value={formatEgp(m.collected)}
            unit={t("money.egp")}
            sub={`${t("home.kpi.cash")} ${formatEgp(m.cash)} ${t("money.egp")}`}
          />
        )}
        {m && (
          <Stat
            icon="receipt"
            label={t("home.kpi.outstanding")}
            value={formatEgp(m.outstanding)}
            unit={t("money.egp")}
            sub={invoicesCount(m.invoices_issued)}
            tone={Number(m.outstanding) > 0 ? "danger" : undefined}
          />
        )}
        {a && patients && (
          <Stat
            icon="users"
            label={t("home.kpi.patients")}
            value={String(patients.seen)}
            sub={
              <>
                <span className="num">+{patients.new}</span> {t("home.kpi.new")}
              </>
            }
          />
        )}
      </div>
      <div className="home__cols">
        {a && <StatusCard counts={a.by_status} />}
        {a && <NextCard rows={a.next} doctor />}
      </div>
      {data.branches.length > 1 && <BranchCard data={data} />}
    </div>
  );
}

function DoctorHome({ data, now }: { data: Home; now: Date }) {
  const a = data.appointments;
  if (!a) return null;
  const next = a.next[0] ?? null;
  // An open visit whose hour has passed is the one they still owe, not the next one coming.
  const late = next !== null && new Date(next.start) < now;
  // The list is the day's work. A cancelled or missed visit is counted under it, not given a row:
  // seven cancelled rows for one patient at the top of the day read as a broken screen.
  const worked = a.rows.filter((r) => r.status !== "cancelled" && r.status !== "noshow");
  const dropped = a.rows.length - worked.length;
  return (
    <div className="home">
      <div className="home__stats">
        <Stat icon="calendar" label={t("home.doctor.total")} value={String(a.total)} />
        <Stat icon="check" label={t("home.doctor.done")} value={String(a.by_status.done)} />
        {/* What is still ahead of them, not what has already gone past: a 7:00 AM visit nobody
            marked is late, and counting it as still to come would hide the problem. */}
        <Stat icon="clock" label={t("home.doctor.left")} value={String(a.upcoming)} />
        {a.overdue > 0 && (
          <Stat
            icon="alert"
            label={t("booking.late")}
            value={String(a.overdue)}
            sub={t("home.doctor.late_sub")}
            tone="danger"
          />
        )}
      </div>
      <div className="card">
        <div className="card__head">
          <div className="card__title">
            <Icon name="user" />
            {t("home.next_patient")}
          </div>

        </div>
        <div className="card__body">
          {next ? (
            <div className="home-next">
              <div>
                <div className="home-next__name">
                  {next.patient.full_name}
                  <span className="home-next__time num">{clockFromIso(next.start)}</span>
                </div>
                <div className="home-next__meta">
                  <span className="num">{next.patient.file_number}</span>
                  {next.reason ? ` · ${next.reason}` : ""}
                </div>
              </div>
              <div className="home-next__flags">
                {late && <span className="pill pill--warn">{t("booking.late")}</span>}
                <StatusPill status={next.status} />
              </div>
            </div>
          ) : (
            <p className="muted">{t("home.none_next")}</p>
          )}
        </div>
      </div>
      <div className="card home-list">
        <div className="card__head">
          <div className="card__title">
            <Icon name="queue" />
            {t("home.doctor.list")}
          </div>
        </div>
        {worked.length ? (
          <div className="card__body card__body--flush">
            <table className="table table--compact">
              <thead>
                <tr>
                  <th>{t("booking.time")}</th>
                  <th>{t("patients.col.name")}</th>
                  <th>{t("booking.reason")}</th>
                  <th>{t("booking.status")}</th>
                </tr>
              </thead>
              <tbody>
                {worked.map((r) => (
                  <tr key={r.id} className={r.id === next?.id ? "is-next" : undefined}>
                    <td className="cell-num">{clockFromIso(r.start)}</td>
                    <td>{r.patient.full_name}</td>
                    <td>{r.reason || "—"}</td>
                    <td className="home__row-status">
                      {isLate(r.status, r.start, now) && (
                        <span className="pill pill--warn">{t("booking.late")}</span>
                      )}
                      <StatusPill status={r.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {dropped > 0 && (
              <p className="home__dropped">
                <span className="num">{a.by_status.cancelled ?? 0}</span> {t("status.cancelled")} ·{" "}
                <span className="num">{a.by_status.noshow ?? 0}</span> {t("status.noshow")}
              </p>
            )}
          </div>
        ) : (
          <div className="card__body">
            <p className="muted">{t("home.doctor.none")}</p>
          </div>
        )}
      </div>
    </div>
  );
}

function BasicHome({ data }: { data: Home }) {
  return (
    <div className="home">
      <div className="card">
        <div className="card__head">
          <div className="card__title">
            <Icon name="box" />
            {t("home.branches")}
          </div>
        </div>
        <div className="card__body">
          <p className="muted">{t("home.basic")}</p>
          <ul className="home__branch-list">
            {data.branches.map((b) => (
              <li key={b.id}>
                <span className="num">{b.code}</span> {b.name_ar}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

/** The reviewer's pending requests: they stay here until he answers them (Youssef, 7 Dec). */
function ApprovalsWaiting({ block }: { block: HomeApprovals }) {
  if (block.count === 0) return null;
  return (
    <div className="card" data-testid="home-approvals">
      <div className="card__head">
        <div className="card__title">
          {t("home.approvals.title")} <span className="num">{block.count}</span>
        </div>
        <div className="spacer" />
        <Link className="btn btn--secondary btn--sm" to="/approvals">
          {t("home.approvals.open")}
        </Link>
      </div>
      <ul className="card__body">
        {block.rows.map((r) => (
          <li key={r.id}>
            <b>{r.patient_name}</b> · {r.procedure} · <span className="num">{r.tooth}</span> ·{" "}
            {r.company}
          </li>
        ))}
        {block.count > block.rows.length && (
          <li className="muted">{t("home.approvals.more")}</li>
        )}
      </ul>
    </div>
  );
}

export function HomePage() {
  const [day, setDay] = useState(() => cairoToday());
  // The clock the "late" mark is read against, refreshed on the same half-minute as the calendar.
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 30_000);
    return () => window.clearInterval(id);
  }, []);
  // The shell's branch drives the figures unless the wider view is on, so the header and the
  // numbers are always about the same place. Picking a branch in the top bar ends the wider view.
  const { current, branches } = useBranch();
  const me = useMe();
  const seesAll = me.data?.role.all_branches ?? false;
  const canChoose = seesAll || branches.length > 1;
  // The wider view belongs to the branch it was picked in, so picking another branch in the top
  // bar ends it - derived from the branch rather than reset by an effect that renders twice.
  const [wideFor, setWideFor] = useState<number | null>(null);
  const showWide = canChoose && wideFor !== null && wideFor === current?.id;
  const q = useHome(day, showWide ? null : (current?.id ?? null));
  const fail = useLoadFailure(q);
  const data = q.data;
  const today = data?.today ?? cairoToday();
  // Named from what the server answered; while it loads, from what was asked.
  const scope = data
    ? data.scope.all_branches
      ? t("home.scope.all")
      : data.scope.branches.length === 1
        ? `${t("shell.branch_label")} ${data.scope.branches[0]?.name_ar ?? ""}`
        : `${t("home.scope.mine")}: ${data.scope.branches.map((b) => b.name_ar).join(" · ")}`
    : showWide
      ? seesAll
        ? t("home.scope.all")
        : t("home.scope.mine")
      : (current?.name_ar ?? "");

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1 className="page-head__title">
            {t("home.title")}
            {day !== today && (
              <span className="pill pill--neutral">
                <Icon name="calendar" /> {longDay(day)}
              </span>
            )}
          </h1>
          <div className="page-head__sub">{scope}</div>
        </div>
        <div className="page-head__actions">
          {canChoose && <ScopeChoice wide={showWide} onChange={(w) => setWideFor(w ? (current?.id ?? null) : null)} current={current} seesAll={seesAll} />}
          <div className="segmented" role="group" aria-label={t("booking.nav_days")}>
            <button
              className="segmented__item"
              type="button"
              aria-label={t("booking.prev_day")}
              onClick={() => setDay(addDays(day, -1))}
            >
              <Icon name="chevron" />
            </button>
            <button
              className={`segmented__item${day === today ? " is-active" : ""}`}
              type="button"
              onClick={() => setDay(today)}
            >
              {t("booking.today")}
            </button>
            <button
              className="segmented__item"
              type="button"
              aria-label={t("booking.next_day")}
              onClick={() => setDay(addDays(day, 1))}
            >
              <Icon name="chevron" className="flip-rtl" />
            </button>
          </div>
        </div>
      </div>

      {q.isPending && !fail.failed ? (
        <div className="card home-empty" role="status">
          <p className="muted">{t("common.loading")}</p>
        </div>
      ) : !data ? (
        <div className="card home-empty">
          <LoadError
            error={fail.error}
            message={t("home.load_error")}
            onRetry={() => void q.refetch()}
          />
        </div>
      ) : (
        <>
          {data.approvals_waiting && <ApprovalsWaiting block={data.approvals_waiting} />}
          {data.view === "own" ? (
            <DoctorHome data={data} now={now} />
          ) : data.view === "team" ? (
            <TeamHome data={data} />
          ) : (
            <BasicHome data={data} />
          )}
        </>
      )}
    </>
  );
}
