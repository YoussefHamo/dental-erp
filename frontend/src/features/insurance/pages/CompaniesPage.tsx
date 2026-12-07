import { shortDate } from "../../../lib/format";
import { useMemo, useState } from "react";
import { Navigate } from "react-router-dom";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { useBranch } from "../../shell/branchContext";
import { useQuery } from "@tanstack/react-query";
import { billingApi } from "../../billing/hooks";
import { formatEgp, parseAmountInput } from "../../billing/money";
import { dmyToIso, isoToDmy, maskDmy } from "../../patients/validation";
import { useAddCompanyPrice, useCompanies, useCompanyPrices, useSaveCompany } from "../hooks";
import type { Company, CompanyKind, PayerKind } from "../types";
import { LoadError } from "../../../design-system/LoadError";
import { useLoadFailure } from "../../../design-system/useLoadFailure";

const GRADES = ["specialist", "consultant"] as const;

function CompanyForm({ company, onDone }: { company?: Company; onDone: (c: Company) => void }) {
  const save = useSaveCompany(company?.id);
  const [name, setName] = useState(company?.name ?? "");
  const [contact, setContact] = useState(company?.contact ?? "");
  const [start, setStart] = useState(isoToDmy(company?.contract_start));
  const [end, setEnd] = useState(isoToDmy(company?.contract_end));
  const [active, setActive] = useState(company?.is_active ?? true);
  const [kind, setKind] = useState<CompanyKind>(company?.kind ?? "price_list");
  // Required on create: an insurance company and a corporate with a transfer letter are different
  // payers, so the form asks instead of letting the server pick one for it. It opens on nothing on
  // purpose: a pre-selected kind is exactly the guess the server rule exists to stop (reviewer, 7 Dec).
  const [payerKind, setPayerKind] = useState<PayerKind | "">(company?.payer_kind ?? "");
  const [percent, setPercent] = useState(company?.share_percent ?? "");
  const [msg, setMsg] = useState("");

  const submit = () => {
    const s = start ? dmyToIso(start) : null;
    const e = end ? dmyToIso(end) : null;
    if (!name.trim()) return setMsg(t("patients.err.required"));
    if (!payerKind) return setMsg(t("co.err.payer_kind"));
    if ((start && s === null) || (end && e === null)) return setMsg(t("co.dates_hint"));
    if (s && e && e < s) return setMsg(t("co.err.dates"));
    const share = kind === "percent" ? parseAmountInput(percent) : null;
    if (kind === "percent" && (share === null || Number(share) <= 0 || Number(share) > 100)) {
      return setMsg(t("co.err.percent"));
    }
    setMsg("");
    save.mutate(
      {
        name,
        contact,
        contract_start: s,
        contract_end: e,
        is_active: active,
        kind,
        payer_kind: payerKind,
        share_percent: kind === "percent" ? share : null,
      },
      {
        onSuccess: onDone,
        onError: (err) => setMsg(err instanceof ApiError && err.code === "duplicate_company" ? t("co.err.duplicate") : t("co.err.generic")),
      },
    );
  };
  return (
    <form className="pt-form" onSubmit={(ev) => { ev.preventDefault(); submit(); }} noValidate>
      <div className="pt-form__grid">
        <div className="field">
          <label className="field__label" htmlFor="co-name">{t("co.name")}<span className="req" aria-hidden="true">*</span></label>
          <input className="input" id="co-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="co-contact">{t("co.contact")}</label>
          <input className="input" id="co-contact" value={contact} onChange={(e) => setContact(e.target.value)} autoComplete="off" />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="co-kind">{t("co.kind")}</label>
          <select className="input" id="co-kind" value={kind} onChange={(e) => setKind(e.target.value as CompanyKind)}>
            <option value="price_list">{t("co.kind.price_list")}</option>
            <option value="percent">{t("co.kind.percent")}</option>
          </select>
        </div>
        <div className="field">
          <label className="field__label" htmlFor="co-payer-kind">{t("co.payer_kind")}<span className="req" aria-hidden="true">*</span></label>
          <select className="input" id="co-payer-kind" value={payerKind} onChange={(e) => setPayerKind(e.target.value as PayerKind | "")}>
            <option value="">{t("co.payer_kind.choose")}</option>
            <option value="insurance">{t("co.payer_kind.insurance")}</option>
            <option value="corporate">{t("co.payer_kind.corporate")}</option>
          </select>
          <span className="caption muted">{t("co.payer_kind_hint")}</span>
        </div>
        {kind === "percent" && (
          <div className="field">
            <label className="field__label" htmlFor="co-percent">{t("co.share_percent")}</label>
            <input className="input input--num" id="co-percent" inputMode="decimal" value={percent} onChange={(e) => setPercent(e.target.value)} />
            <span className="caption muted">{t("co.percent_hint")}</span>
          </div>
        )}
        <div className="field">
          <label className="field__label" htmlFor="co-start">{t("co.contract_start")}</label>
          <input className="input input--num" id="co-start" inputMode="numeric" maxLength={10} placeholder={t("patients.hint.birth")} value={start} onChange={(e) => setStart(maskDmy(e.target.value))} />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="co-end">{t("co.contract_end")}</label>
          <input className="input input--num" id="co-end" inputMode="numeric" maxLength={10} placeholder={t("patients.hint.birth")} value={end} onChange={(e) => setEnd(maskDmy(e.target.value))} />
        </div>
        <div className="field">
          <label className="check"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /><span>{t("co.active")}</span></label>
        </div>
      </div>
      {msg && <p className="field__error" role="alert">{msg}</p>}
      <div className="pt-form__actions">
        <button className="btn btn--secondary" type="submit" disabled={save.isPending}>{t("co.save")}</button>
      </div>
    </form>
  );
}

function PriceList({ company, canAdd }: { company: Company; canAdd: boolean }) {
  if (company.kind === "percent") {
    return (
      <div className="card">
        <div className="card__head">
          <div className="card__title">{t("co.prices")} · {company.name}</div>
        </div>
        <p className="pt-pad muted">{t("co.percent_no_prices")}</p>
      </div>
    );
  }
  return <PriceRows company={company} canAdd={canAdd} />;
}

function PriceRows({ company, canAdd }: { company: Company; canAdd: boolean }) {
  const { branches, current } = useBranch();
  const prices = useCompanyPrices(company.id);
  const add = useAddCompanyPrice(company.id);
  const procedures = useQuery({
    queryKey: ["catalogue", current?.id, "all"],
    queryFn: () => billingApi.catalogueAll(current?.id as number),
    enabled: canAdd && !!current,
  });
  const [proc, setProc] = useState("");
  const [branch, setBranch] = useState("");
  const [grade, setGrade] = useState<string>("specialist");
  const [amount, setAmount] = useState("");
  const [from, setFrom] = useState("");
  const [msg, setMsg] = useState("");
  const rows = prices.data ?? [];

  const submit = () => {
    const amt = parseAmountInput(amount);
    const iso = dmyToIso(from);
    if (!proc || !(branch || current) || amt === null || iso === null) return setMsg(t("bill.err.invalid"));
    setMsg("");
    add.mutate(
      { procedure: Number(proc), branch: Number(branch || current?.id), grade, amount: amt, effective_from: iso },
      { onSuccess: () => { setAmount(""); }, onError: () => setMsg(t("co.price.err")) },
    );
  };
  return (
    <div className="card" style={{ marginTop: "var(--space-4)" }}>
      <div className="card__head">
        <div><div className="card__title">{t("co.prices")} · {company.name}</div><div className="caption muted">{t("co.prices_sub")}</div></div>
      </div>
      <div className="lines-scroll">
        <table className="lines">
          <thead><tr><th>{t("co.price.procedure")}</th><th>{t("co.price.branch")}</th><th>{t("co.price.grade")}</th><th className="cell-num">{t("co.price.amount")}</th><th>{t("co.price.from")}</th></tr></thead>
          <tbody>
            {/* A failed read cannot say the company has no prices; the same claim-on-a-failed-read
                that the appointments card made (audit, 7 Dec). */}
            {prices.isError && <tr><td colSpan={5} className="muted"><p role="alert">{t("co.prices_load_error")}</p></td></tr>}
            {rows.length === 0 && !prices.isPending && !prices.isError && <tr><td colSpan={5} className="muted">{t("co.prices_empty")}</td></tr>}
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.procedure.name_ar}</td>
                <td><span className="num ltr">{r.branch.code}</span></td>
                <td>{t(`co.price.grade.${r.grade}` as never)}</td>
                <td className="cell-num">{formatEgp(r.amount)}</td>
                <td><span className="date">{shortDate(r.effective_from)}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {canAdd ? (
        <form className="card__body pt-form" onSubmit={(ev) => { ev.preventDefault(); submit(); }} noValidate>
          <div className="pt-form__grid">
            <div className="field"><label className="field__label" htmlFor="pr-proc">{t("co.price.procedure")}</label>
              <div className="select-wrap"><select className="select" id="pr-proc" value={proc} onChange={(e) => setProc(e.target.value)}>
                <option value="">—</option>
                {(procedures.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name_ar}</option>)}
              </select></div>
              {/* An empty picker with no word about it looks like a catalogue with nothing in it,
                  and the form then refuses every submit without saying why (audit, 7 Dec). */}
              {procedures.isError && <span className="field__hint" role="alert">{t("co.price.proc_load_error")}</span>}</div>
            <div className="field"><label className="field__label" htmlFor="pr-branch">{t("co.price.branch")}</label>
              <div className="select-wrap"><select className="select" id="pr-branch" value={branch || String(current?.id ?? "")} onChange={(e) => setBranch(e.target.value)}>
                {branches.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}
              </select></div></div>
            <div className="field"><label className="field__label" htmlFor="pr-grade">{t("co.price.grade")}</label>
              <div className="select-wrap"><select className="select" id="pr-grade" value={grade} onChange={(e) => setGrade(e.target.value)}>
                {GRADES.map((g) => <option key={g} value={g}>{t(`co.price.grade.${g}` as never)}</option>)}
              </select></div></div>
            <div className="field"><label className="field__label" htmlFor="pr-amount">{t("co.price.amount")}</label>
              <input className="input input--num" id="pr-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="850.00" /></div>
            <div className="field"><label className="field__label" htmlFor="pr-from">{t("co.price.from")}</label>
              <input className="input input--num" id="pr-from" inputMode="numeric" maxLength={10} placeholder={t("patients.hint.birth")} value={from} onChange={(e) => setFrom(maskDmy(e.target.value))} /></div>
          </div>
          {msg && <p className="field__error" role="alert">{msg}</p>}
          <div className="pt-form__actions"><button className="btn btn--secondary" type="submit" disabled={add.isPending}>{t("co.price.add")}</button></div>
        </form>
      ) : <p className="card__body caption muted">{t("co.price.owner_only")}</p>}
    </div>
  );
}

export function CompaniesPage() {
  const me = useMe().data;
  const perms = me?.permissions ?? [];
  const list = useCompanies(perms.includes("companies.read"));
  const fail = useLoadFailure(list);
  const [selected, setSelected] = useState<number | "new" | null>(null);
  const companies = useMemo(() => list.data ?? [], [list.data]);
  const company = typeof selected === "number" ? companies.find((c) => c.id === selected) : undefined;
  if (me && !perms.includes("companies.read")) return <Navigate to="/" replace />;
  const canManage = perms.includes("companies.manage");

  return (
    <main className="page">
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("co.title")}</h1>
          <p className="page-head__sub">{t("co.sub")}</p>
        </div>
        <div className="spacer" />
        {canManage && <button className="btn btn--glass btn--sm" type="button" onClick={() => setSelected("new")}>{t("co.add")}</button>}
      </div>
      <div className="card">
        {fail.failed && (
          <div className="card__body">
            <LoadError error={fail.error} message={t("co.load_error")} onRetry={() => void list.refetch()} small />
          </div>
        )}
        <div className="lines-scroll">
          <table className="lines">
            <thead><tr><th>{t("co.name")}</th><th>{t("co.contract")}</th><th>{t("co.contact")}</th><th>{t("co.status")}</th><th /></tr></thead>
            <tbody>
              {companies.length === 0 && !list.isPending && !fail.failed && <tr><td colSpan={5} className="muted">{t("co.empty")}</td></tr>}
              {companies.map((c) => (
                <tr key={c.id} aria-selected={selected === c.id}>
                  <td><b>{c.name}</b>{c.payer_kind && <div className="caption muted">{t(`co.payer_kind.${c.payer_kind}` as never)}</div>}</td>
                  <td><span className="date">{c.contract_start || c.contract_end ? `${shortDate(c.contract_start) || "…"} - ${shortDate(c.contract_end) || "…"}` : t("co.open_ended")}</span></td>
                  <td>{c.contact || "—"}</td>
                  <td><span className={`pill ${c.is_active ? "pill--success" : "pill--neutral"}`}><span className="pill__dot" />{c.is_active ? t("co.active") : t("co.inactive")}</span></td>
                  <td><button className="btn btn--secondary btn--sm" type="button" onClick={() => setSelected(c.id)}>{canManage ? t("co.edit") : t("co.prices")}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {selected === "new" && canManage && (
        <div className="card" style={{ marginTop: "var(--space-4)" }}>
          <div className="card__head"><div className="card__title">{t("co.add")}</div></div>
          <div className="card__body"><CompanyForm onDone={(c) => setSelected(c.id)} /></div>
        </div>
      )}
      {company && (
        <>
          {canManage && (
            <div className="card" style={{ marginTop: "var(--space-4)" }}>
              <div className="card__head"><div className="card__title">{t("co.edit")} · {company.name}</div></div>
              <div className="card__body"><CompanyForm key={company.id + (company.contact ?? "") + company.is_active} company={company} onDone={() => undefined} /></div>
            </div>
          )}
          <PriceList company={company} canAdd={perms.includes("companies.prices.manage")} />
        </>
      )}
    </main>
  );
}
