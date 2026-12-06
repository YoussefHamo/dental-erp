import { useState } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useCounterActions } from "../hooks";
import type { ClinicRow, CounterRow } from "../types";

const failure = (err: unknown) =>
  err instanceof ApiError && err.message ? err.message : t("perm.err.generic");

/** Clinics by name, and the counters that group them. A counter is where a person sits for their
 *  shift and what the day view opens on; it never restricts a booking. */
export function CounterSettings({
  branchId,
  clinics,
  counters,
}: {
  branchId: number;
  clinics: ClinicRow[];
  counters: CounterRow[];
}) {
  const actions = useCounterActions(branchId);
  const [clinicName, setClinicName] = useState("");
  const [counterName, setCounterName] = useState("");
  const [clinicDraft, setClinicDraft] = useState<Record<number, string>>({});
  const [counterDraft, setCounterDraft] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState("");

  const run = async (work: () => Promise<unknown>) => {
    setMsg("");
    try {
      await work();
    } catch (err) {
      setMsg(failure(err));
    }
  };

  const addClinic = () =>
    run(async () => {
      if (!clinicName.trim()) return;
      await actions.addClinic.mutateAsync(clinicName.trim());
      setClinicName("");
    });

  const addCounter = () =>
    run(async () => {
      if (!counterName.trim()) return;
      await actions.addCounter.mutateAsync({ name: counterName.trim(), clinic_ids: [] });
      setCounterName("");
    });

  const move = (index: number, delta: number) =>
    run(async () => {
      const to = index + delta;
      if (to < 0 || to >= counters.length) return;
      const ids = counters.map((c) => c.id);
      const moved = [...ids];
      moved.splice(to, 0, ...moved.splice(index, 1));
      await actions.reorder.mutateAsync(moved);
    });

  const toggleClinic = (counter: CounterRow, clinicId: number, on: boolean) =>
    run(async () => {
      const next = on
        ? [...counter.clinic_ids, clinicId]
        : counter.clinic_ids.filter((id) => id !== clinicId);
      await actions.setClinics.mutateAsync({ id: counter.id, clinic_ids: next });
    });

  return (
    <>
      <div className="card" id="sched-clinics">
        <div className="card__head">
          <div>
            <div className="card__title">{t("sched.clinics_list")}</div>
            <div className="card__sub">{t("sched.clinics_list_hint")}</div>
          </div>
        </div>
        <div className="card__body">
          {msg && <p className="field__error" role="alert">{msg}</p>}
          <ul className="counter-list">
            {clinics.map((row) => {
              const draft = clinicDraft[row.id] ?? row.name;
              const changed = draft.trim() !== row.name;
              return (
                <li className="counter-list__row" key={row.id}>
                  <input
                    className="input"
                    aria-label={`${t("sched.clinic_name")} ${row.name}`}
                    value={draft}
                    onChange={(e) => setClinicDraft((now) => ({ ...now, [row.id]: e.target.value }))}
                  />
                  <button
                    className="btn btn--glass btn--sm"
                    type="button"
                    disabled={!changed || !draft.trim() || actions.renameClinic.isPending}
                    onClick={() =>
                      run(async () => {
                        await actions.renameClinic.mutateAsync({ id: row.id, name: draft.trim() });
                        setClinicDraft((now) => {
                          const next = { ...now };
                          delete next[row.id];
                          return next;
                        });
                      })
                    }
                  >
                    {t("common.save")}
                  </button>
                  <button
                    className="btn btn--ghost btn--sm"
                    type="button"
                    aria-label={`${t("sched.remove")} ${row.name}`}
                    disabled={actions.removeClinic.isPending}
                    onClick={() =>
                      run(() => actions.removeClinic.mutateAsync(row.id))
                    }
                  >
                    <Icon name="x" />
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="counter-add">
            <input
              className="input"
              placeholder={t("sched.clinic_name")}
              aria-label={t("sched.clinic_name")}
              value={clinicName}
              onChange={(e) => setClinicName(e.target.value)}
            />
            <button className="btn btn--glass" type="button" onClick={addClinic} disabled={!clinicName.trim()}>
              <Icon name="plus" />
              <span>{t("sched.add_clinic")}</span>
            </button>
          </div>
        </div>
      </div>

      <div className="card" id="sched-counters">
        <div className="card__head">
          <div>
            <div className="card__title">{t("sched.counters")}</div>
            <div className="card__sub">{t("sched.counters_hint")}</div>
          </div>
        </div>
        <div className="card__body">
          {counters.length === 0 && <p className="muted">{t("sched.counters_none")}</p>}
          <ul className="counter-list">
            {counters.map((row, index) => {
              const draft = counterDraft[row.id] ?? row.name;
              const changed = draft.trim() !== row.name;
              return (
                <li className="counter-list__card" key={row.id}>
                  <div className="counter-list__row">
                    <input
                      className="input"
                      aria-label={`${t("sched.counter_name")} ${row.name}`}
                      value={draft}
                      onChange={(e) => setCounterDraft((now) => ({ ...now, [row.id]: e.target.value }))}
                    />
                    <button
                      className="btn btn--glass btn--sm"
                      type="button"
                      disabled={!changed || !draft.trim() || actions.renameCounter.isPending}
                      onClick={() =>
                        run(async () => {
                          await actions.renameCounter.mutateAsync({ id: row.id, name: draft.trim() });
                          setCounterDraft((now) => {
                            const next = { ...now };
                            delete next[row.id];
                            return next;
                          });
                        })
                      }
                    >
                      {t("common.save")}
                    </button>
                    <button
                      className="btn btn--ghost btn--sm"
                      type="button"
                      aria-label={t("sched.counter_up")}
                      disabled={index === 0}
                      onClick={() => move(index, -1)}
                    >
                      <Icon name="chevron-down" className="flip-v" />
                    </button>
                    <button
                      className="btn btn--ghost btn--sm"
                      type="button"
                      aria-label={t("sched.counter_down")}
                      disabled={index === counters.length - 1}
                      onClick={() => move(index, 1)}
                    >
                      <Icon name="chevron-down" />
                    </button>
                    <button
                      className="btn btn--ghost btn--sm"
                      type="button"
                      aria-label={`${t("sched.remove")} ${row.name}`}
                      disabled={actions.removeCounter.isPending}
                      onClick={() => run(() => actions.removeCounter.mutateAsync(row.id))}
                    >
                      <Icon name="x" />
                    </button>
                  </div>
                  <div className="counter-list__clinics">
                    {clinics.length === 0 && <span className="muted">{t("sched.counters_no_clinics")}</span>}
                    {clinics.map((clinic) => (
                      <label className="check" key={clinic.id}>
                        <input
                          type="checkbox"
                          checked={row.clinic_ids.includes(clinic.id)}
                          onChange={(e) => toggleClinic(row, clinic.id, e.target.checked)}
                        />
                        <span>{clinic.name}</span>
                      </label>
                    ))}
                  </div>
                </li>
              );
            })}
          </ul>
          <div className="counter-add">
            <input
              className="input"
              placeholder={t("sched.counter_name")}
              aria-label={t("sched.counter_name")}
              value={counterName}
              onChange={(e) => setCounterName(e.target.value)}
            />
            <button className="btn btn--glass" type="button" onClick={addCounter} disabled={!counterName.trim()}>
              <Icon name="plus" />
              <span>{t("sched.add_counter")}</span>
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
