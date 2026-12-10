import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { t } from "../../../i18n";
import { clockFromIso } from "../../../lib/clock";
import { shortDate } from "../../../lib/format";
import { useLiveSignal } from "../../../lib/live";
import { billError } from "../../billing/errors";
import { useMe } from "../../auth/hooks";
import type { Patient } from "../../patients/types";
import { usePatientApprovals } from "../../insurance/hooks";
import { usePatientAppointments } from "../../appointments/hooks";
import { Dialog } from "../../appointments/components/Dialog";
import { cairoDay } from "../../appointments/time";
import { EntriesTable } from "./EntriesTable";
import { useAddEntry, useChart, usePlans, usePriorApproval, useSetToothCondition } from "../hooks";

import type { ChartView, Dentition, PriorApproval, ProcedureType, ToothEntry } from "../types";

/** The right jaw is drawn from the crops; the left jaw is the same crop mirrored in code (spec 04). */
const MIRROR_QUADRANT: Record<string, string> = { "2": "1", "3": "4", "6": "5", "7": "8" };
const PER_QUADRANT: Record<Dentition, number> = { permanent: 8, primary: 5 };
const UPPER: Record<Dentition, [string, string]> = { permanent: ["1", "2"], primary: ["5", "6"] };
const LOWER: Record<Dentition, [string, string]> = { permanent: ["4", "3"], primary: ["8", "7"] };
const LETTERS = "ABCDE";

const label = (dentition: Dentition, n: number) =>
  dentition === "primary" ? LETTERS[n - 1]! : String(n);

/** Outward tooth first, so the right quadrant ends at the midline on screen. */
function archTeeth(dentition: Dentition, quadrant: string) {
  const count = PER_QUADRANT[dentition];
  const numbers = quadrant === UPPER[dentition][0] || quadrant === LOWER[dentition][0]
    ? Array.from({ length: count }, (_, i) => count - i)
    : Array.from({ length: count }, (_, i) => i + 1);
  return numbers;
}

/**
 * The money band as the tooth's existing colour modifier (Youssef, 7 Dec): the chart paints green
 * only when the company covers the whole price, so an approved ninety percent reads yellow.
 */
const BAND_CLASS: Record<string, string> = {
  waiting: "requested",
  full: "approved",
  share: "partial",
  rejected: "rejected",
};

function latestByTooth(entries: ToothEntry[]): Map<string, ToothEntry> {
  const map = new Map<string, ToothEntry>();
  for (const e of entries) {
    const seen = map.get(e.tooth);
    if (!seen || seen.created_at < e.created_at) map.set(e.tooth, e);
  }
  return map;
}

export function ChartTab({ patient, appointment }: { patient: Patient; appointment?: number }) {
  const me = useMe().data;
  const canRead = me?.permissions.includes("chart.read") ?? false;
  const canWrite = me?.permissions.includes("chart.write") ?? false;
  // Completing a procedure is a permission, not a role (Youssef, 8 Dec): the owner holds it, so the
  // option is offered to whoever holds chart.complete rather than to the doctor role alone.
  const canComplete = me?.permissions.includes("chart.complete") ?? false;
  const canUncomplete = me?.permissions.includes("chart.uncomplete") ?? false;
  const [dentition, setDentition] = useState<Dentition>("permanent");
  const [view, setView] = useState<ChartView>("side");
  const [typeId, setTypeId] = useState<number | null>(null);
  const [status, setStatus] = useState("planned");
  const [condition, setCondition] = useState("");
  const [planId, setPlanId] = useState<number | null>(null);
  // A repeat of the same procedure on the same tooth: the doctor is told the earlier approval's
  // date and chooses (Youssef, 5 Dec). Nothing is written until they answer.
  const [repeat, setRepeat] = useState<{ tooth: string; prior: PriorApproval } | null>(null);
  const priorApproval = usePriorApproval(patient.id);

  const q = useChart(patient.id, dentition, canRead);
  // This file's own chart stamp: when another screen writes to this patient's chart, this one
  // refetches. Another patient's chart never moves it.
  const live = useLiveSignal(patient.branch.id, patient.id);
  const qc = useQueryClient();
  useEffect(() => {
    if (live.chart > 0) void qc.invalidateQueries({ queryKey: ["chart", patient.id] });
  }, [live.chart, patient.id, qc]);
  const canReadPlans = me?.permissions.includes("plans.read") ?? false;
  const canRequest = me?.permissions.includes("approvals.request") ?? false;
  const canUndo = me?.permissions.includes("chart.undo_request") ?? false;
  const approvalsQ = usePatientApprovals(patient.id, canRead);
  const plansQ = usePlans(patient.id, canReadPlans);
  const addEntry = useAddEntry(patient.id);
  // Opened from a visit, the chart says which visit it is charting into (Youssef, 5 Dec). The
  // list is the patient's own appointments, so a doctor who may not read them just gets the
  // plain line and nothing breaks.
  const canReadAppointments = me?.permissions.includes("appointments.read") ?? false;
  const apptsQ = usePatientAppointments(patient.id, appointment !== undefined && canReadAppointments);
  const visit = apptsQ.data?.results.find((a) => a.id === appointment);
  const saveCondition = useSetToothCondition(patient.id);

  const types = q.data?.procedure_types ?? [];
  // The first type is selected until the user picks another one; no effect needed.
  const selectedType = types.find((x) => x.id === typeId) ?? types[0] ?? null;

  const painted = useMemo(() => latestByTooth(q.data?.entries ?? []), [q.data]);
  const conditions = useMemo(() => {
    const m = new Map<string, string>();
    for (const c of q.data?.tooth_conditions ?? []) m.set(c.tooth, c.condition);
    return m;
  }, [q.data]);

  if (!canRead) return <p className="pt-pad" role="status">{t("pt.chart.denied")}</p>;
  if (q.isPending) return <p className="pt-pad" role="status">{t("common.loading")}</p>;
  if (q.isError) return <p className="pt-pad" role="alert">{t("common.generic_error")}</p>;

  async function writeEntry(tooth: string, askApproval: boolean) {
    if (!selectedType) return;
    await addEntry.mutateAsync({
      dentition,
      tooth,
      procedure_type: selectedType.id,
      status,
      ...(planId ? { plan: planId } : {}),
      ...(appointment ? { appointment } : {}),
      ...(askApproval ? { ask_approval: true } : {}),
    });
  }

  async function onTooth(tooth: string) {
    if (!canWrite) return;
    if (condition) {
      await saveCondition.mutateAsync({ dentition, tooth, condition });
      return;
    }
    if (!selectedType) return;
    // An insured patient may have had this same procedure approved on this tooth before.
    if (patient.payer_type === "corporate") {
      const prior = await priorApproval.mutateAsync({ tooth, procedureType: selectedType.id });
      if (prior.found) {
        setRepeat({ tooth, prior });
        return;
      }
    }
    await addEntry.mutateAsync({
      dentition,
      tooth,
      procedure_type: selectedType.id,
      status,
      ...(planId ? { plan: planId } : {}),
      // The visit the chart was opened from, so a later visit is told apart from a double-click
      // (Youssef, 5 Dec). The patient-file path sends none and the Cairo day stands in.
      ...(appointment ? { appointment } : {}),
    });
  }

  const cell = (quadrant: string, n: number) => {
    const fdi = `${quadrant}${n}`;
    const mirror = MIRROR_QUADRANT[quadrant];
    const source = mirror ? `${mirror}${n}` : fdi;
    const src = `/teeth/${dentition === "permanent" ? "perm" : "primary"}/${source}-${view}.png`;
    const entry = painted.get(fdi);
    const color = entry?.procedure_type.color;
    const st = entry?.status;
    return (
      <button
        key={fdi}
        type="button"
        className={`tooth tooth--${view}${st ? ` tooth--${st}` : ""}${conditions.get(fdi) ? " tooth--state" : ""}`}
        style={color && st !== "completed" && st !== "completed_outside" ? { borderColor: color } : undefined}
        aria-label={`${t("pt.chart.tooth")} ${label(dentition, n)} ${fdi}`}
        data-testid={`tooth-${fdi}`}
        disabled={!canWrite || (!condition && !selectedType)}
        onClick={() => void onTooth(fdi)}
      >
        <img className="tooth__img" src={src} alt="" style={mirror ? { transform: "scaleX(-1)" } : undefined} />
        {color && (st === "completed" || st === "completed_outside" || st === "in_progress") && (
          <span
            className={`tooth__fill tooth__fill--${st}`}
            style={{
              background: color,
              maskImage: `url(${src})`,
              WebkitMaskImage: `url(${src})`,
              // The fill must be mirrored with the tooth, or it lands on the wrong cusps.
              transform: mirror ? "scaleX(-1)" : undefined,
            }}
          />
        )}
        <span className="tooth__no">{label(dentition, n)}</span>
        {entry?.claim_band && entry.claim_band !== "none" && (
          <span
            className={`tooth__claim tooth__claim--${BAND_CLASS[entry.claim_band]}`}
            title={t(`chart.band.${entry.claim_band}` as Parameters<typeof t>[0])}
          />
        )}
      </button>
    );
  };

  const arch = (quadrants: [string, string], title: string) => (
    <div className="chart-arch">
      <div className="chart-arch__title">{title}</div>
      <div className="chart-arch__row">
        {quadrants.map((qd) => (
          <div className="chart-quadrant-wrap" key={qd}>
            <div className="chart-quadrant">
              {archTeeth(dentition, qd).map((n) => cell(qd, n))}
            </div>
            <span className="chart-quadrant__label">{t(`pt.chart.quad.${qd}` as Parameters<typeof t>[0])}</span>
          </div>
        ))}
      </div>
    </div>
  );

  return (
    <div className="pt-body pt-body--scroll pt-body--single">
      <div className="card chart">
        <div className="card__head">
          <div className="card__title">{t("pt.chart.title")}</div>
          <div className="chart__switches">
            <div className="chart__chips" role="group" aria-label={t("pt.chart.dentition")}>
              {(["permanent", "primary"] as Dentition[]).map((d) => (
                <button key={d} type="button" className="filter-chip" aria-pressed={dentition === d} onClick={() => setDentition(d)}>
                  {t(d === "permanent" ? "pt.chart.permanent" : "pt.chart.primary")}
                </button>
              ))}
            </div>
            <div className="chart__chips" role="group" aria-label={t("pt.chart.view")}>
              {(["side", "top"] as ChartView[]).map((v) => (
                <button key={v} type="button" className="filter-chip" aria-pressed={view === v} onClick={() => setView(v)}>
                  {t(v === "side" ? "pt.chart.side" : "pt.chart.top")}
                </button>
              ))}
            </div>
          </div>
        </div>

        {appointment !== undefined && (
          <p className="caption muted" role="status" data-testid="visit-note">
            {visit ? (
              <>
                {t("pt.chart.visit")}{" "}
                <span className="date">{shortDate(cairoDay(visit.start))}</span>{" "}
                <span className="num ltr">{clockFromIso(visit.start)}</span> · {visit.doctor.full_name}
              </>
            ) : (
              t("pt.chart.visit_plain")
            )}
          </p>
        )}
        {repeat && (
          // A modal, not a strip: the doctor either approves and it goes to the reviewer, or
          // cancels and nothing is recorded. Clicking outside, Escape and the close button are all
          // off, so there is no way to carry on entering the procedure behind it (Youssef, 5 Dec).
          <Dialog
            title={t("pt.chart.repeat_title")}
            onClose={() => setRepeat(null)}
            dismissible={false}
            closeButton
            footer={
              <>
                <button
                  type="button"
                  className="btn btn--primary"
                  data-testid="repeat-approve"
                  disabled={addEntry.isPending}
                  onClick={async () => {
                    const tooth = repeat.tooth;
                    await writeEntry(tooth, true);
                    setRepeat(null);
                  }}
                >
                  {t("pt.chart.repeat_approve")}
                </button>
                <button
                  type="button"
                  className="btn btn--secondary"
                  data-testid="repeat-cancel"
                  disabled={addEntry.isPending}
                  onClick={() => setRepeat(null)}
                >
                  {t("pt.chart.repeat_cancel")}
                </button>
              </>
            }
          >
            <p style={{ margin: 0 }}>
              {t("pt.chart.repeat_body")}{" "}
              <span className="date">{shortDate(repeat.prior.decided_on ?? "")}</span>
              {repeat.prior.company ? ` · ${repeat.prior.company}` : ""}
            </p>
            <p style={{ margin: "8px 0 0" }} data-testid="repeat-rule">
              {t("pt.chart.repeat_rule")}
            </p>
          </Dialog>
        )}
        {!canWrite && <p className="lock-note" role="status">{t("pt.chart.readonly")}</p>}
        {addEntry.isError && <p className="lock-note" role="alert">{billError(addEntry.error)}</p>}

        <div className="chart__tools">
          <label className="chart__field">
            <span className="field__label">{t("pt.chart.type")}</span>
            <select className="input" value={selectedType?.id ?? ""} onChange={(e) => setTypeId(Number(e.target.value))} disabled={!canWrite}>
              {types.map((x) => (
                <option key={x.id} value={x.id}>{x.name_ar}</option>
              ))}
            </select>
          </label>
          <label className="chart__field">
            <span className="field__label">{t("pt.chart.status")}</span>
            <select className="input" value={status} onChange={(e) => setStatus(e.target.value)} disabled={!canWrite}>
              <option value="planned">{t("chart.status.planned")}</option>
              <option value="in_progress">{t("chart.status.in_progress")}</option>
              {canComplete && <option value="completed">{t("chart.status.completed")}</option>}
              {canComplete && <option value="completed_outside">{t("chart.status.completed_outside")}</option>}
            </select>
          </label>
          {canReadPlans && (
            <label className="chart__field">
              <span className="field__label">{t("pt.chart.plan")}</span>
              <select className="input" value={planId ?? ""} onChange={(e) => setPlanId(e.target.value ? Number(e.target.value) : null)} disabled={!canWrite}>
                <option value="">{t("pt.chart.plan_none")}</option>
                {(plansQ.data?.results ?? []).filter((p) => p.status === "proposed").map((p) => (
                  <option key={p.id} value={p.id}>{p.title}</option>
                ))}
              </select>
            </label>
          )}
          <label className="chart__field">
            <span className="field__label">{t("pt.chart.condition")}</span>
            <select className="input" value={condition} onChange={(e) => setCondition(e.target.value)} disabled={!canWrite}>
              <option value="">{t("pt.chart.condition_none")}</option>
              <option value="missing">{t("chart.condition.missing")}</option>
              <option value="crown">{t("chart.condition.crown")}</option>
              <option value="implant">{t("chart.condition.implant")}</option>
            </select>
          </label>
        </div>

        {arch(UPPER[dentition], t("pt.chart.upper"))}
        {arch(LOWER[dentition], t("pt.chart.lower"))}

        <div className="chart__legend">
          <span className="chart__legend-title">{t("pt.chart.claim_legend")}</span>
          {(["requested", "partial", "approved", "rejected"] as const).map((c) => (
            <span className="chart__legend-item" key={c}>
              <span className={`chart__dot chart__dot--${c}`} />
              {t(`approvals.status.${c}` as Parameters<typeof t>[0])}
            </span>
          ))}
        </div>

        <div className="chart__legend">
          <span className="chart__legend-title">{t("pt.chart.legend")}</span>
          {types.map((x: ProcedureType) => (
            <span className="chart__legend-item" key={x.id}>
              <span className="chart__dot" style={{ background: x.color }} />
              {x.name_ar}
            </span>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="card__head">
          <div>
            <div className="card__title">{t("pt.chart.entries")}</div>
            <div className="card__sub">{t("pt.chart.entries_hint")}</div>
          </div>
        </div>
        <EntriesTable
          patient={patient.id}
          entries={q.data?.entries ?? []}
          approvals={approvalsQ.data ?? []}
          canRequest={canRequest}
          canUndo={canUndo}
          canComplete={canComplete}
          canUncomplete={canUncomplete}
        />
      </div>
    </div>
  );
}
