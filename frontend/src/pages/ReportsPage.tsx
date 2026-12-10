import { useState } from "react";

import { DateField } from "../design-system/DateField";
import { Icon } from "../design-system/Icon";
import { useMe } from "../features/auth/hooks";
import { useBranch } from "../features/shell/branchContext";
import { useReports } from "../features/reports/hooks";
import type { Report, ReportMoneyRow } from "../features/reports/types";
import { addDays, cairoToday } from "../features/appointments/time";
import { formatEgp, fromPiasters, toPiasters } from "../features/billing/money";
import { t } from "../i18n";
import { formatLongDate } from "../lib/format";
import { LoadError } from "../design-system/LoadError";

/** The day on the centre's clock, as a date the long formatter can print. Noon keeps a day from
 *  sliding backwards through a timezone conversion. */
const longDay = (day: string) => formatLongDate(new Date(`${day}T12:00:00Z`));
const iso = (d: Date) => d.toISOString().slice(0, 10);
const monthStart = (day: string) => `${day.slice(0, 7)}-01`;
const previousMonthStart = (day: string) => {
  const d = new Date(`${monthStart(day)}T12:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() - 1);
  return iso(d);
};
/** The period, in words, so a number can never be quoted without it. */
const periodText = (start: string, end: string) =>
  start === end ? longDay(start) : `${longDay(start)} - ${longDay(end)}`;

/** A column total, added up in piasters so it is the sum of the rows and not of their rounding. */
const sumOf = (rows: ReportMoneyRow[], field: "gross" | "patient" | "company") =>
  formatEgp(fromPiasters(rows.reduce((total, row) => total + toPiasters(row[field]), 0)));

function PeriodPill({ start, end }: { start: string; end: string }) {
  return (
    <span className="pill pill--neutral">
      <Icon name="calendar" /> {periodText(start, end)}
    </span>
  );
}

function MoneyCard({
  label,
  value,
  unit,
  sub,
  tone,
}: {
  label: string;
  value: string;
  unit?: string;
  sub?: string;
  tone?: "danger";
}) {
  return (
    <div className={`card home-stat${tone ? ` home-stat--${tone}` : ""}`}>
      <div className="home-stat__label">
        <Icon name="receipt" />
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

function MoneyTable({
  title,
  rows,
  start,
  end,
  withCode,
  note,
}: {
  title: string;
  rows: ReportMoneyRow[];
  start: string;
  end: string;
  withCode?: boolean;
  note?: string;
}) {
  return (
    <div className="card">
      <div className="card__head">
        <div className="card__title">
          <Icon name="chart" />
          {title}
        </div>
        <span className="muted reports__period">{periodText(start, end)}</span>
      </div>
      <div className="card__body reports__table-wrap">
        <table className="table reports__table">
          <thead>
            <tr>
              <th>{t("reports.col.name")}</th>
              <th>{t("reports.col.procedures")}</th>
              <th>{t("reports.col.gross")}</th>
              <th>{t("reports.col.patient")}</th>
              <th>{t("reports.col.company")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={5} className="muted">
                  {t("reports.empty")}
                </td>
              </tr>
            ) : (
              rows.map((row) => (
                <tr key={row.key}>
                  <td>
                    {row.name}
                    {withCode && row.code && <span className="muted"> · {row.code}</span>}
                  </td>
                  <td className="cell-num num" data-label={t("reports.col.procedures")}>
                    {row.procedures}
                  </td>
                  <td className="cell-num num" data-label={t("reports.col.gross")}>
                    {formatEgp(row.gross)}
                  </td>
                  <td className="cell-num num" data-label={t("reports.col.patient")}>
                    {formatEgp(row.patient)}
                  </td>
                  <td className="cell-num num" data-label={t("reports.col.company")}>
                    {formatEgp(row.company)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
          {rows.length > 0 && (
            <tfoot>
              <tr>
                <th>{t("reports.col.grand_total")}</th>
                <th className="cell-num num" data-label={t("reports.col.procedures")}>
                  {rows.reduce((n, row) => n + row.procedures, 0)}
                </th>
                <th className="cell-num num" data-label={t("reports.col.gross")}>
                  {sumOf(rows, "gross")}
                </th>
                <th className="cell-num num" data-label={t("reports.col.patient")}>
                  {sumOf(rows, "patient")}
                </th>
                <th className="cell-num num" data-label={t("reports.col.company")}>
                  {sumOf(rows, "company")}
                </th>
              </tr>
            </tfoot>
          )}
        </table>
      </div>
      {note && <p className="reports__note muted">{note}</p>}
    </div>
  );
}

function ReportBody({ data }: { data: Report }) {
  const { start, end } = data;
  const m = data.money;
  const a = data.attendance;
  // Whose money the per-doctor table is: a manager's report covers their own branches only, and
  // the screen has to say so where the doctors are listed, not only in the page head.
  const doctorNote = data.scope.all_branches ? t("reports.doctor_note.all") : t("reports.doctor_note.mine");
  return (
    <div className="reports">
      <div className="reports__cards">
        <MoneyCard
          label={t("reports.kpi.collected")}
          value={formatEgp(m.collected)}
          unit={t("money.egp")}
          sub={`${t("reports.kpi.cash")} ${formatEgp(m.cash)} ${t("money.egp")}`}
        />
        <MoneyCard label={t("reports.kpi.refunded")} value={formatEgp(m.refunded)} unit={t("money.egp")} />
        <MoneyCard
          label={t("reports.kpi.outstanding")}
          value={formatEgp(m.outstanding)}
          unit={t("money.egp")}
          tone={Number(m.outstanding) > 0 ? "danger" : undefined}
        />
        <MoneyCard label={t("reports.kpi.invoices")} value={String(m.invoices_issued)} />
      </div>

      {/* Three lines, one idea each: the owner read the first version as one sentence he had to
          parse. The figures are the same four the invoice screen uses, nothing new is computed. */}
      <div className="reports__bridge">
        <p className="reports__bridge-line">
          {t("reports.bridge.invoices")} <b className="num">{formatEgp(data.bridge.invoiced)}</b> ={" "}
          {t("reports.bridge.paid")} <b className="num">{formatEgp(data.bridge.paid)}</b> +{" "}
          {t("reports.bridge.advance")} <b className="num">{formatEgp(data.bridge.advance)}</b> +{" "}
          {t("reports.bridge.due")} <b className="num">{formatEgp(data.bridge.outstanding)}</b>
        </p>
        <p className="reports__bridge-line">
          {t("reports.bridge.unbacked")} <b className="num">{formatEgp(data.bridge.unbacked)}</b>{" "}
          {t("reports.bridge.unbacked_what")}
        </p>
        <p className="reports__bridge-line">
          {t("reports.bridge.unissued")} <b className="num">{formatEgp(data.bridge.completed_unissued)}</b>{" "}
          {t("reports.bridge.unissued_what")}
        </p>
      </div>

      <MoneyTable title={t("reports.by_branch")} rows={data.by_branch} start={start} end={end} withCode />
      <MoneyTable
        title={t("reports.by_doctor")}
        rows={data.by_doctor}
        start={start}
        end={end}
        note={doctorNote}
      />
      <MoneyTable title={t("reports.by_procedure")} rows={data.by_procedure} start={start} end={end} />

      <div className="reports__pair">
        <div className="card">
          <div className="card__head">
            <div className="card__title">
              <Icon name="wallet" />
              {t("reports.receivables")}
            </div>
            <span className="muted reports__period">{periodText(start, end)}</span>
          </div>
          <div className="card__body">
            {data.receivables === null ? (
              <p className="muted">{t("reports.receivables.none")}</p>
            ) : data.receivables.companies.length === 0 ? (
              <p className="muted">{t("reports.receivables.empty")}</p>
            ) : (
              <>
                <div className="reports__figures">
                  <span>
                    {t("reports.receivables.claimed")} <b className="num">{formatEgp(data.receivables.claimed)}</b>
                  </span>
                  <span>
                    {t("reports.receivables.paid")} <b className="num">{formatEgp(data.receivables.paid)}</b>
                  </span>
                  <span>
                    {t("reports.receivables.due")} <b className="num">{formatEgp(data.receivables.due)}</b>
                  </span>
                </div>
                <ul className="reports__list">
                  {data.receivables.companies.map((company) => (
                    <li key={company.key}>
                      <span>{company.name}</span>
                      <span className="num">{formatEgp(company.due)}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        </div>

        <div className="card">
          <div className="card__head">
            <div className="card__title">
              <Icon name="calendar" />
              {t("reports.attendance")}
            </div>
            <span className="muted reports__period">{periodText(start, end)}</span>
          </div>
          <div className="card__body">
            <div className="reports__figures">
              <span>
                {t("reports.attendance.seen")} <b className="num">{a.seen}</b>
              </span>
              <span>
                {t("reports.attendance.missed")} <b className="num">{a.missed}</b>
              </span>
              <span>
                {t("reports.attendance.rate")}{" "}
                <b className="num">
                  {a.no_show_bp === null ? "—" : `${(a.no_show_bp / 100).toFixed(1)}%`}
                </b>
              </span>
            </div>
            {a.no_show_bp === null && <p className="muted">{t("reports.attendance.none")}</p>}
          </div>
        </div>
      </div>
    </div>
  );
}

export function ReportsPage() {
  const today = cairoToday();
  const [start, setStart] = useState(() => monthStart(today));
  const [end, setEnd] = useState(() => today);
  const me = useMe();
  const { current, branches } = useBranch();
  // This screen's own scope, because the shell's switcher always names exactly one branch: the
  // header above a screen must be true for every screen under it (reviewer, 6 Dec).
  //
  // It opens on the shell's branch, so the header and the screen agree from the first paint. The
  // wider scope is one press away, and it is offered to anyone whose report can legitimately span
  // more than one branch - the owner's every branch, a manager's own three - because a manager
  // reading MI+NS+SM together is a report they had before this control existed (reviewer, 6 Dec).
  const seesAll = me.data?.role.all_branches ?? false;
  const canChoose = seesAll || branches.length > 1;
  const [wholeCentre, setWholeCentre] = useState(false);
  const branchId = canChoose && wholeCentre ? null : (current?.id ?? null);
  const q = useReports(start, end, branchId);
  const data = q.data;
  const scopeChoice = canChoose ? (
    <div className="segmented" role="group" aria-label={t("reports.scope")}>
      <button
        className={`segmented__item${wholeCentre ? " is-active" : ""}`}
        type="button"
        onClick={() => setWholeCentre(true)}
      >
        {seesAll ? t("home.scope.all") : t("home.scope.mine")}
      </button>
      <button
        className={`segmented__item${!wholeCentre ? " is-active" : ""}`}
        type="button"
        onClick={() => setWholeCentre(false)}
      >
        {current ? `${t("shell.branch_label")} ${current.name_ar}` : t("home.scope.mine")}
      </button>
    </div>
  ) : null;

  const scope = data
    ? data.scope.all_branches
      ? t("home.scope.all")
      : data.scope.branches.length === 1
        ? `${t("shell.branch_label")} ${data.scope.branches[0]?.name_ar ?? ""}`
        : `${t("home.scope.mine")}: ${data.scope.branches.map((b) => b.name_ar).join(" · ")}`
    : (current?.name_ar ?? "");

  const pick = (from: string, to: string) => {
    setStart(from);
    setEnd(to);
  };

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1 className="page-head__title">
            {t("reports.title")}
            <PeriodPill start={start} end={end} />
          </h1>
          <div className="page-head__sub">{scope}</div>
        </div>
        <div className="page-head__actions reports__presets">
          <div className="segmented" role="group" aria-label={t("reports.period")}>
            <button
              className={`segmented__item${start === today && end === today ? " is-active" : ""}`}
              type="button"
              onClick={() => pick(today, today)}
            >
              {t("reports.preset.today")}
            </button>
            <button
              className={`segmented__item${start === addDays(today, -6) && end === today ? " is-active" : ""}`}
              type="button"
              onClick={() => pick(addDays(today, -6), today)}
            >
              {t("reports.preset.week")}
            </button>
            <button
              className={`segmented__item${start === monthStart(today) && end === today ? " is-active" : ""}`}
              type="button"
              onClick={() => pick(monthStart(today), today)}
            >
              {t("reports.preset.month")}
            </button>
            <button
              className={`segmented__item${start === previousMonthStart(today) && end === addDays(monthStart(today), -1) ? " is-active" : ""}`}
              type="button"
              onClick={() => pick(previousMonthStart(today), addDays(monthStart(today), -1))}
            >
              {t("reports.preset.last_month")}
            </button>
          </div>
          {scopeChoice}
          <DateField label={t("reports.from")} value={start} max={end} onChange={setStart} />
          <DateField label={t("reports.to")} value={end} min={start} onChange={setEnd} />
        </div>
      </div>

      {q.isPending ? (
        <div className="card home-empty" role="status">
          <p className="muted">{t("common.loading")}</p>
        </div>
      ) : !data ? (
        // A refusal is not a failure: the report is not this person's to read, and the card says
        // so with no retry (LoadError). Anything else keeps the retry (Main, 6 Dec).
        <div className="card home-empty">
          <LoadError
            error={q.error}
            message={t("reports.load_error")}
            onRetry={() => void q.refetch()}
            forbidden={t("reports.err.forbidden")}
          />
        </div>
      ) : (
        <ReportBody data={data} />
      )}
    </>
  );
}
