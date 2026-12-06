import { useMemo, useState } from "react";

import { Dialog } from "../../appointments/components/Dialog";
import { BookingDialog } from "../../appointments/components/BookingDialog";
import { useSchedule } from "../../appointments/hooks";
import { dayWindow } from "../../appointments/time";
import { t, type MessageKey } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { clockFromIso } from "../../../lib/clock";
import { shortDate } from "../../../lib/format";
import { useMe } from "../../auth/hooks";
import type { BookingSource } from "../../appointments/types";
import type { Gender, PatientRow } from "../../patients/types";
import { duplicateOf } from "../../patients/components/saveError";
import { useBranch } from "../../shell/branchContext";
import {
  useComplaintActions,
  useComplaints,
  useContacts,
  useCreatePatient,
  useExistingPatient,
  useLogContact,
  usePatientSearch,
  useToday,
} from "../hooks";
import type { CrmChannel, CrmOutcome, CrmPerson } from "../types";
import { EmptyState } from "../../../design-system/EmptyState";
import { LoadError } from "../../../design-system/LoadError";

const errText = (err: unknown): string => {
  if (err instanceof ApiError) {
    const known: Record<string, string> = {
      crm_channel_not_allowed: "crm.err.channel",
      crm_booking_required: "crm.err.booking",
      crm_complaint_required: "crm.err.complaint",
    };
    const key = known[err.code];
    if (key) return t(key as MessageKey);
  }
  return t("common.generic_error");
};

const ALL_CHANNELS: CrmChannel[] = ["call", "whatsapp", "page", "social"];

const today = () => new Date().toLocaleDateString("en-CA"); // the day the desk is working

function timeOf(iso: string | null): string {
  return iso ? clockFromIso(iso) : "—";
}

export function CrmPage() {
  const me = useMe().data;
  const { current } = useBranch();
  const permissions = me?.permissions ?? [];
  const canCall = permissions.includes("crm.callcentre");
  const canModeration = permissions.includes("crm.moderation");
  const allowed = canCall || canModeration || permissions.includes("crm.complaint_manage");

  const day = today();
  const contacts = useContacts(current?.id, day);
  const report = useToday(current?.id, day);
  const log = useLogContact();
  const canComplain = permissions.includes("crm.complaint_manage");
  const complaints = useComplaints(current?.id, "open", canComplain);
  // A complaint is not done when it is handled: the queue keeps the handled ones until someone
  // closes them, which is the third state in the brief.
  const handled = useComplaints(current?.id, "handled", canComplain);
  const complaintActions = useComplaintActions();
  const [resolving, setResolving] = useState<{ id: number; text: string } | null>(null);
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState("");
  // A booking made from a contact opens the normal booking dialog and carries its source. The
  // contact is written once the visit exists, so it can point at it.
  const canBook = permissions.includes("appointments.write") && (canCall || canModeration);
  // The CRM books for the whole branch: a call is not a counter, so the view is never narrowed.
  const sched = useSchedule(current?.id, day, "all", canBook);
  const [pending, setPending] = useState<{
    patient: PatientRow;
    source: BookingSource;
    channel: CrmChannel;
    direction: "in" | "out";
    note: string;
  } | null>(null);
  const win = useMemo(() => dayWindow(sched.data?.hours ?? null, sched.data?.doctors ?? []), [sched.data]);
  const firstDoctor = sched.data?.doctors.find((d) => d.hours) ?? sched.data?.doctors[0];
  const durations = sched.data?.durations ?? [];
  const defaultDur = durations.includes(30) ? 30 : (durations[0] ?? 30);

  const rows = useMemo(() => contacts.data?.results ?? [], [contacts.data]);
  const channels: CrmChannel[] = [
    ...(canCall ? (["call"] as CrmChannel[]) : []),
    ...(canModeration ? (["whatsapp", "page", "social"] as CrmChannel[]) : []),
  ];

  // The report, grouped the way the branch reads it: per person, per channel. The counts come
  // from the server (today_summary), so this screen cannot show a different number than the API.
  const byStaff = useMemo(() => {
    const map = new Map<string, { person: CrmPerson | null; counts: Partial<Record<CrmChannel, number>> }>();
    for (const row of report.data?.contacts ?? []) {
      const key = String(row.staff?.id ?? 0);
      const entry = map.get(key) ?? { person: row.staff, counts: {} };
      entry.counts[row.channel] = (entry.counts[row.channel] ?? 0) + row.count;
      map.set(key, entry);
    }
    return [...map.values()];
  }, [report.data]);

  if (!allowed) return <main className="page"><p role="status">{t("crm.denied")}</p></main>;

  return (
    <main className="page">
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("crm.title")}</h1>
          <div className="page-head__sub">
            <span className="date">{shortDate(day)}</span> · <span className="ltr num">{current?.code ?? "—"}</span>
          </div>
        </div>
        <div className="page-head__actions">
          <button className="btn btn--glass btn--sm" type="button" onClick={() => { setMsg(""); setOpen(true); }}>
            {t("crm.log")}
          </button>
        </div>
      </div>
      {msg && <p className="field__error" role="alert">{msg}</p>}

      {report.data && (
        <div className="card crm-today">
          <div className="card__head"><div className="card__title">{t("crm.today")}</div></div>
          <div className="crm-today__rows">
            {byStaff.length === 0 && <div className="crm-today__row muted">{t("crm.report.no_contacts")}</div>}
            {byStaff.map((entry) => (
              <div className="crm-today__row" key={entry.person?.id ?? 0}>
                <span>{entry.person?.full_name ?? t("crm.unknown")}</span>
                <span className="caption muted">
                  {ALL_CHANNELS
                    .filter((ch) => entry.counts[ch])
                    .map((ch) => `${t(`crm.channel.${ch}` as MessageKey)} ${entry.counts[ch]}`)
                    .join(" · ")}
                </span>
              </div>
            ))}
            <div className="crm-today__sep" />
            <div className="crm-today__row crm-today__row--count">
              <span>{t("crm.report.call_centre")}</span>
              <span className="num">{report.data.bookings.call_centre}</span>
            </div>
            <div className="crm-today__row crm-today__row--count">
              <span>{t("crm.report.moderation")}</span>
              <span className="num">{report.data.bookings.moderation}</span>
            </div>
            <div className="crm-today__row crm-today__row--count">
              <span>{t("crm.report.open_complaints")}</span>
              <span className="num">{report.data.open_complaints}</span>
            </div>
          </div>
        </div>
      )}

      {contacts.isPending && <p className="muted" role="status">{t("common.loading")}</p>}
      {contacts.isError && (
        <div className="card__body">
          <LoadError error={contacts.error} message={t("crm.load_error")} onRetry={() => void contacts.refetch()} small />
        </div>
      )}
      <EmptyState failed={contacts.isError}>
        {!contacts.isPending && rows.length === 0 && (
          <div className="card"><div className="card__body muted">{t("crm.empty")}</div></div>
        )}
      </EmptyState>
      {rows.map((row) => (
        <div className="card crm-row" key={row.id}>
          <div className="card__head">
            <div className="card__title">
              {row.patient.full_name}{" "}
              <span className="ltr num muted">{row.patient.file_number}</span>
            </div>
            <div className="spacer" />
            <span className="pill pill--neutral">
              <span className="pill__dot" />
              {t(`crm.channel.${row.channel}` as MessageKey)}
            </span>
          </div>
          <div className="crm-row__facts">
            <div>
              <span className="inv-fact__k">{t("crm.time")}</span>
              <span className="num">{timeOf(row.created_at)}</span>
            </div>
            <div>
              <span className="inv-fact__k">{t("crm.by")}</span>
              <span>{row.created_by?.full_name ?? "—"}</span>
            </div>
            <div>
              <span className="inv-fact__k">{t("crm.direction")}</span>
              <span>{t(`crm.direction.${row.direction}` as MessageKey)}</span>
            </div>
            <div>
              <span className="inv-fact__k">{t("crm.outcome")}</span>
              <span>{t(`crm.outcome.${row.outcome}` as MessageKey)}</span>
            </div>
          </div>
          {row.note && <p className="crm-row__note">{row.note}</p>}
        </div>
      ))}

      {canComplain && (
        <>
          <h2 className="section-title">
            {t("crm.complaints")}
            {complaints.data && complaints.data.results.length > 0 && (
              <span className="muted"> {complaints.data.results.length}</span>
            )}
          </h2>
          {complaints.data && complaints.data.results.length === 0 && (
            <div className="card"><div className="card__body muted">{t("crm.complaints_empty")}</div></div>
          )}
          {(complaints.data?.results ?? []).map((row) => (
            <div className="card crm-complaint" key={row.id}>
              <div className="card__head">
                <div className="card__title">
                  {row.patient.full_name}{" "}
                  <span className="ltr num muted">{row.patient.file_number}</span>
                </div>
                <div className="spacer" />
                <span className="pill pill--neutral">
                  <span className="pill__dot" />
                  {t(`crm.channel.${row.channel}` as MessageKey)}
                </span>
              </div>
              <p className="crm-row__note">{row.subject}</p>
              <div className="crm-row__facts">
                <div>
                  <span className="inv-fact__k">{t("crm.opened_by")}</span>
                  <span>{row.opened_by?.full_name ?? "—"}</span>
                </div>
                <div>
                  <span className="inv-fact__k">{t("crm.time")}</span>
                  <span className="num">{timeOf(row.created_at)}</span>
                </div>
              </div>
              <div className="refund-row__actions">
                {resolving?.id === row.id ? (
                  <>
                    <input
                      className="input"
                      aria-label={t("crm.resolve_hint")}
                      placeholder={t("crm.resolve_hint")}
                      value={resolving.text}
                      onChange={(e) => setResolving({ id: row.id, text: e.target.value })}
                    />
                    <button
                      className="btn btn--glass btn--sm"
                      type="button"
                      disabled={complaintActions.handle.isPending}
                      onClick={async () => {
                        try {
                          await complaintActions.handle.mutateAsync({ id: row.id, resolution: resolving.text });
                          setResolving(null);
                        } catch (err) {
                          setMsg(errText(err));
                        }
                      }}
                    >
                      {t("crm.save")}
                    </button>
                    <button className="btn btn--secondary btn--sm" type="button" onClick={() => setResolving(null)}>
                      {t("bill.cancel")}
                    </button>
                  </>
                ) : (
                  <button className="btn btn--secondary btn--sm" type="button" onClick={() => setResolving({ id: row.id, text: "" })}>
                    {t("crm.resolve")}
                  </button>
                )}
              </div>
            </div>
          ))}
        </>
      )}

      {canComplain && (handled.data?.results.length ?? 0) > 0 && (
        <>
          <h2 className="section-title">
            {t("crm.handled")}
            <span className="muted"> {handled.data?.results.length}</span>
          </h2>
          {(handled.data?.results ?? []).map((row) => (
            <div className="card crm-complaint" key={row.id}>
              <div className="card__head">
                <div className="card__title">
                  {row.patient.full_name}{" "}
                  <span className="ltr num muted">{row.patient.file_number}</span>
                </div>
                <div className="spacer" />
                <span className="pill pill--neutral">
                  <span className="pill__dot" />
                  {t(`crm.channel.${row.channel}` as MessageKey)}
                </span>
              </div>
              <p className="crm-row__note">{row.subject}</p>
              <div className="crm-row__facts">
                <div>
                  <span className="inv-fact__k">{t("crm.resolution")}</span>
                  <span>{row.resolution || "—"}</span>
                </div>
                <div>
                  <span className="inv-fact__k">{t("crm.by")}</span>
                  <span>{row.handled_by?.full_name ?? "—"}</span>
                </div>
              </div>
              <div className="refund-row__actions">
                <button
                  className="btn btn--secondary btn--sm"
                  type="button"
                  disabled={complaintActions.close.isPending}
                  onClick={async () => {
                    try {
                      await complaintActions.close.mutateAsync(row.id);
                    } catch (err) {
                      setMsg(errText(err));
                    }
                  }}
                >
                  {t("crm.close")}
                </button>
              </div>
            </div>
          ))}
        </>
      )}

      {open && current && (
        <LogDialog
          branch={current.id}
          channels={channels}
          canComplain={canComplain}
          canBook={canBook}
          busy={log.isPending}
          onBook={(patient, channel, direction, note) => {
            setOpen(false);
            setPending({
              patient,
              source: channel === "call" ? "call_centre" : "moderation",
              channel,
              direction,
              note,
            });
          }}
          onClose={() => setOpen(false)}
          onSave={async (body, complaintSubject) => {
            try {
              let complaint: number | null = null;
              if (complaintSubject !== null) {
                const raised = await complaintActions.open.mutateAsync({
                  patient: body.patient,
                  channel: body.channel,
                  subject: complaintSubject,
                  branch: body.branch,
                });
                complaint = raised.id;
              }
              await log.mutateAsync({ ...body, outcome: complaint ? "complaint" : body.outcome, complaint });
              setOpen(false);
            } catch (err) {
              setMsg(errText(err));
              setOpen(false);
            }
          }}
        />
      )}

      {pending && current && sched.data && firstDoctor && (
        <BookingDialog
          day={day}
          branchId={current.id}
          doctors={sched.data.doctors}
          durations={durations}
          initial={{ doctor: firstDoctor.id, start: win.open, dur: defaultDur }}
          window={win}
          appointments={sched.data.appointments}
          initialPatient={pending.patient}
          source={pending.source}
          onBooked={(made) => {
            void log
              .mutateAsync({
                patient: pending.patient.id,
                channel: pending.channel,
                direction: pending.direction,
                outcome: "booking",
                note: pending.note,
                branch: current.id,
                appointment: made.id,
              })
              .catch((err) => setMsg(errText(err)));
          }}
          onClose={() => setPending(null)}
        />
      )}
    </main>
  );
}

function LogDialog({
  branch,
  channels,
  canComplain,
  canBook,
  busy,
  onBook,
  onClose,
  onSave,
}: {
  branch: number;
  channels: CrmChannel[];
  canComplain: boolean;
  canBook: boolean;
  busy: boolean;
  onBook: (patient: PatientRow, channel: CrmChannel, direction: "in" | "out", note: string) => void;
  onClose: () => void;
  onSave: (
    body: {
      patient: number;
      channel: CrmChannel;
      direction: "in" | "out";
      outcome: CrmOutcome;
      note: string;
      branch: number;
    },
    complaintSubject: string | null,
  ) => Promise<void>;
}) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<PatientRow | null>(null);
  const [channel, setChannel] = useState<CrmChannel>(channels[0] ?? "call");
  const [direction, setDirection] = useState<"in" | "out">("in");
  const [outcome, setOutcome] = useState<CrmOutcome>("inquiry");
  const [note, setNote] = useState("");
  const [subject, setSubject] = useState("");
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newGender, setNewGender] = useState<Gender | "">("");
  const [err, setErr] = useState("");
  const [dup, setDup] = useState<{ id: number; full_name: string; file_number: string } | null>(null);

  const search = usePatientSearch(q, q.trim().length >= 3 && !picked);
  const found = search.data?.results ?? [];
  const maker = useCreatePatient();
  const linker = useExistingPatient();

  const createNew = async () => {
    setErr("");
    setDup(null);
    if (!newGender) return setErr(t("crm.err.gender"));
    try {
      const made = await maker.mutateAsync({
        full_name: newName.trim(),
        phone_raw: newPhone.trim(),
        gender: newGender,
      });
      setPicked(made);
    } catch (e) {
      // The server already found the file this number belongs to: show it and offer to use it,
      // instead of an error that sends the desk round the houses.
      const match = duplicateOf(e)?.matches?.[0];
      if (match) {
        setDup(match);
        setErr(t("crm.dup.found"));
        return;
      }
      setErr(errText(e));
    }
  };

  return (
    <Dialog
      title={t("crm.log")}
      onClose={onClose}
      footer={
        <>
          <button className="btn btn--secondary" type="button" onClick={onClose}>{t("bill.cancel")}</button>
          {canBook && (
            <button
              className="btn btn--secondary"
              type="button"
              disabled={!picked}
              onClick={() => picked && onBook(picked, channel, direction, note)}
            >
              {t("crm.book")}
            </button>
          )}
          <button
            className="btn btn--glass"
            type="button"
            disabled={!picked || busy || (outcome === "complaint" && subject.trim().length < 3)}
            onClick={() => {
              if (!picked) return;
              void onSave(
                { patient: picked.id, channel, direction, outcome, note, branch },
                outcome === "complaint" ? subject.trim() : null,
              );
            }}
          >
            {t("crm.save")}
          </button>
        </>
      }
    >
      {err && <p className="field__error" role="alert">{err}</p>}
      <div className="field">
        <label className="field__label" htmlFor="crm-q">{t("crm.find_patient")}</label>
        <input
          id="crm-q"
          className="input"
          value={picked ? `${picked.full_name} · ${picked.file_number}` : q}
          onChange={(e) => { setPicked(null); setQ(e.target.value); }}
          placeholder={t("crm.find_hint")}
        />
        {!picked && found.length > 0 && (
          <div className="crm-found">
            {found.slice(0, 6).map((p) => (
              <button
                key={p.id}
                type="button"
                className="crm-found__row"
                onClick={() => setPicked(p)}
              >
                <span>{p.full_name}</span>
                <span className="ltr num muted">{p.file_number}</span>
                <span className="ltr num muted">{p.phone}</span>
              </button>
            ))}
          </div>
        )}
        {!picked && q.trim().length >= 3 && !search.isFetching && found.length === 0 && (
          <div className="crm-new">
            <p className="caption muted">{t("crm.new_patient")}</p>
            <input className="input" aria-label={t("crm.new_name")} placeholder={t("crm.new_name")} value={newName} onChange={(e) => setNewName(e.target.value)} />
            <input className="input input--num" aria-label={t("crm.new_phone")} placeholder={t("crm.new_phone")} value={newPhone} onChange={(e) => setNewPhone(e.target.value)} />
            <select
              className="input"
              aria-label={t("crm.gender")}
              value={newGender}
              onChange={(e) => setNewGender(e.target.value as Gender | "")}
            >
              <option value="">{t("crm.gender.none")}</option>
              <option value="female">{t("crm.gender.female")}</option>
              <option value="male">{t("crm.gender.male")}</option>
            </select>
            <button
              className="btn btn--secondary btn--sm"
              type="button"
              disabled={!newName.trim() || !newPhone.trim() || !newGender}
              onClick={() => void createNew()}
            >
              {t("crm.create_patient")}
            </button>
            {dup && (
              <button
                className="btn btn--secondary btn--sm"
                type="button"
                onClick={async () => {
                  const full = await linker.mutateAsync(dup.id);
                  setPicked(full);
                  setDup(null);
                  setErr("");
                }}
              >
                {t("crm.dup.use")} · <span className="ltr num">{dup.file_number}</span>
              </button>
            )}
          </div>
        )}
      </div>

      <div className="field">
        <label className="field__label" htmlFor="crm-ch">{t("crm.channel")}</label>
        <select id="crm-ch" className="input" value={channel} onChange={(e) => setChannel(e.target.value as CrmChannel)}>
          {channels.map((ch) => (
            <option key={ch} value={ch}>{t(`crm.channel.${ch}` as MessageKey)}</option>
          ))}
        </select>
      </div>

      <div className="field">
        <label className="field__label" htmlFor="crm-dir">{t("crm.direction")}</label>
        <select id="crm-dir" className="input" value={direction} onChange={(e) => setDirection(e.target.value as "in" | "out")}>
          <option value="in">{t("crm.direction.in")}</option>
          <option value="out">{t("crm.direction.out")}</option>
        </select>
      </div>

      <div className="field">
        <label className="field__label" htmlFor="crm-out">{t("crm.outcome")}</label>
        <select id="crm-out" className="input" value={outcome} onChange={(e) => setOutcome(e.target.value as CrmOutcome)}>
          <option value="inquiry">{t("crm.outcome.inquiry")}</option>
          <option value="follow_up">{t("crm.outcome.follow_up")}</option>
          {canComplain && <option value="complaint">{t("crm.outcome.complaint")}</option>}
        </select>
      </div>

      {outcome === "complaint" && (
        <div className="field">
          <label className="field__label" htmlFor="crm-subject">{t("crm.subject")}</label>
          <input id="crm-subject" className="input" value={subject} onChange={(e) => setSubject(e.target.value)} />
        </div>
      )}

      <div className="field">
        <label className="field__label" htmlFor="crm-note">{t("crm.note")}</label>
        <input id="crm-note" className="input" value={note} onChange={(e) => setNote(e.target.value)} />
      </div>
    </Dialog>
  );
}
