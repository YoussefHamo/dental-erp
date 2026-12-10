import { shortDate } from "../../../lib/format";
import { Fragment, useEffect, useState } from "react";
import { Navigate } from "react-router-dom";

import { t } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { cairoToday } from "../../appointments/time";
import { formatEgp, parseAmountInput } from "../../billing/money";
import { dmyToIso, isoToDmy, maskDmy } from "../../patients/validation";
import { useBranch } from "../../shell/branchContext";
import { useAddPrice, useGradeList, usePriceBook } from "../hooks";
import type { PriceBookRow, PriceSource } from "../types";
import { LoadError } from "../../../design-system/LoadError";
import { TypeNotesPanel } from "../components/TypeNotesPanel";

/** "سعر الفرع" or "سعر المركز": where the number on the row came from (MONEY-RULES 4). */
function SourceLabel({ source }: { source: PriceSource }) {
  return (
    <span className={`pill ${source === "branch" ? "pill--success" : "pill--neutral"}`}>
      <span className="pill__dot" />
      {source === "branch" ? t("pr.src.branch") : t("pr.src.center")}
    </span>
  );
}

/** A change is a new row dated from today by default: a price is never edited (MONEY-RULES 1). */
function ChangePriceForm({
  row,
  branch,
  onDone,
}: {
  row: PriceBookRow;
  branch: number;
  onDone: () => void;
}) {
  const save = useAddPrice();
  const [amount, setAmount] = useState(row.amount ?? "");
  const [from, setFrom] = useState(isoToDmy(cairoToday()));
  const [msg, setMsg] = useState("");

  const submit = () => {
    const amt = parseAmountInput(amount);
    const iso = dmyToIso(from);
    if (amt === null) return setMsg(t("pr.err.amount"));
    if (iso === null) return setMsg(t("pr.err.date"));
    setMsg("");
    save.mutate(
      {
        procedure: row.procedure,
        branch,
        grade: row.grade,
        amount: amt,
        effective_from: iso,
      },
      { onSuccess: onDone, onError: () => setMsg(t("pr.err.generic")) },
    );
  };

  return (
    <form
      className="pt-form"
      onSubmit={(ev) => {
        ev.preventDefault();
        submit();
      }}
      noValidate
    >
      <div className="pt-form__grid">
        <div className="field">
          <label className="field__label" htmlFor={`pr-amount-${row.procedure}-${row.grade}`}>
            {t("pr.amount")}
          </label>
          <input
            className="input input--num"
            id={`pr-amount-${row.procedure}-${row.grade}`}
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            placeholder="850.00"
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`pr-from-${row.procedure}-${row.grade}`}>
            {t("pr.from")}
          </label>
          <input
            className="input input--num"
            id={`pr-from-${row.procedure}-${row.grade}`}
            inputMode="numeric"
            maxLength={10}
            value={from}
            onChange={(e) => setFrom(maskDmy(e.target.value))}
            placeholder={t("pr.date_hint")}
          />
        </div>
      </div>
      <p className="caption muted">{t("pr.change_sub")}</p>
      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button className="btn btn--secondary btn--sm" type="submit" disabled={save.isPending}>
          {t("pr.save")}
        </button>
        <button className="btn btn--ghost btn--sm" type="button" onClick={onDone}>
          {t("pr.cancel")}
        </button>
      </div>
    </form>
  );
}

export function PricesPage() {
  const me = useMe().data;
  const perms = me?.permissions ?? [];
  const canRead = perms.includes("pricing.read");
  const canManage = perms.includes("pricing.manage");
  const { branches, current } = useBranch();
  // A pick here is a look at another branch, remembered with the branch it was made in: changing
  // the shell's branch starts over from it, derived rather than reset by an effect.
  const [pick, setPick] = useState<{ branch: number; forBranch: number | undefined } | null>(null);
  const chosen = pick && pick.forBranch === current?.id ? pick.branch : null;
  const branch = chosen ?? current?.id ?? null;
  const [tab, setTab] = useState<"prices" | "types">("prices");
  const [grade, setGrade] = useState("");
  const [typed, setTyped] = useState("");
  const [needle, setNeedle] = useState("");
  const [editing, setEditing] = useState<string | null>(null);

  // The filter asks the server once typing pauses, not on every keystroke.
  useEffect(() => {
    const id = window.setTimeout(() => setNeedle(typed.trim()), 250);
    return () => window.clearTimeout(id);
  }, [typed]);

  const book = usePriceBook(branch, grade, needle, canRead);
  // The tabs are not the rows: their own read keeps them when a filtered row load fails.
  const gradeList = useGradeList(branch, canRead);

  if (me && !canRead) return <Navigate to="/" replace />;

  const rows = book.data?.rows ?? [];
  const grades = gradeList.data ?? book.data?.grades ?? [];
  const gradeName = (code: string) => grades.find((g) => g.code === code)?.name_ar ?? code;

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("pr.title")}</h1>
          <p className="page-head__sub">{t("pr.sub")}</p>
        </div>
        <div className="spacer" />
        {tab === "prices" && (
          <div className="field">
            <label className="field__label" htmlFor="pr-branch">
              {t("pr.branch")}
            </label>
            <div className="select-wrap">
              <select
                className="select"
                id="pr-branch"
                value={branch ?? ""}
                onChange={(e) => {
                  setEditing(null);
                  setPick({ branch: Number(e.target.value), forBranch: current?.id });
                }}
              >
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.code} · {b.name_ar}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}
      </div>

      <div className="tabs" role="tablist" aria-label={t("pr.title")}>
        <button
          className="tab"
          type="button"
          role="tab"
          aria-selected={tab === "prices"}
          onClick={() => setTab("prices")}
        >
          {t("pr.tab.prices")}
        </button>
        <button
          className="tab"
          type="button"
          role="tab"
          aria-selected={tab === "types"}
          onClick={() => setTab("types")}
        >
          {t("pr.tab.types")}
        </button>
      </div>

      {tab === "prices" ? (
      <div className="card">
        <div className="card__head">
          <div>
            <div className="card__title">{book.data?.branch.name_ar ?? t("pr.title")}</div>
            <div className="caption muted">
              {canManage ? t("pr.sub_owner") : t("pr.owner_only")}
            </div>
          </div>
          <div className="spacer" />
          <div className="field">
            <label className="field__label" htmlFor="pr-filter">
              {t("pr.filter_label")}
            </label>
            <input
              className="input"
              id="pr-filter"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              placeholder={t("pr.filter")}
              autoComplete="off"
            />
          </div>
        </div>

        <div className="tabs" role="tablist">
          {[{ code: "", name_ar: t("pr.all_grades") }, ...grades].map((g) => (
            <button
              key={g.code || "all"}
              className="tab"
              type="button"
              role="tab"
              aria-selected={grade === g.code}
              onClick={() => {
                setEditing(null);
                setGrade(g.code);
              }}
            >
              {g.name_ar}
            </button>
          ))}
        </div>

        {book.isError && (
          <div className="card__body">
            <LoadError
              error={book.error}
              message={t("pr.error")}
              onRetry={() => void book.refetch()}
              small
            />
          </div>
        )}
        {book.isPending && <p className="card__body caption muted">{t("common.loading")}</p>}

        {!book.isPending && !book.isError && (
          <div className="lines-scroll">
            <table className="lines">
              <thead>
                <tr>
                  <th>{t("pr.procedure")}</th>
                  <th>{t("pr.grade")}</th>
                  <th className="cell-num">{t("pr.amount")}</th>
                  <th>{t("pr.source")}</th>
                  <th>{t("pr.from")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 && (
                  <tr>
                    <td colSpan={6} className="muted">
                      {needle ? t("pr.no_match") : t("pr.empty")}
                    </td>
                  </tr>
                )}
                {rows.map((r) => {
                  const key = `${r.procedure}-${r.grade}`;
                  return (
                    <Fragment key={key}>
                      <tr>
                        <td>
                          <b>{r.name_ar}</b>
                          <div className="caption muted">
                            {r.code} · {r.category}
                            {r.is_active ? "" : ` · ${t("pr.inactive")}`}
                          </div>
                        </td>
                        <td>{gradeName(r.grade)}</td>
                        <td className="cell-num">
                          {r.amount === null ? (
                            <span className="muted">{t("pr.no_price")}</span>
                          ) : (
                            <span className="num">{formatEgp(r.amount)}</span>
                          )}
                          {r.pending && (
                            <div className="caption">
                              {t("pr.pending_from")} <span className="date">{shortDate(r.pending.effective_from)}</span>:{" "}
                              <span className="num">{formatEgp(r.pending.amount)}</span>
                              {" · "}
                              {r.pending.source === "branch"
                                ? t("pr.src.branch")
                                : t("pr.src.center")}
                            </div>
                          )}
                        </td>
                        <td>{r.source ? <SourceLabel source={r.source} /> : "—"}</td>
                        <td>
                          <span className="num">
                            {r.effective_from ? shortDate(r.effective_from) : "—"}
                          </span>
                        </td>
                        <td>
                          {canManage && editing !== key && (
                            <button
                              className="btn btn--secondary btn--sm"
                              type="button"
                              onClick={() => setEditing(key)}
                            >
                              {r.amount === null ? t("pr.set_price") : t("pr.change")}
                            </button>
                          )}
                        </td>
                      </tr>
                      {editing === key && branch !== null && (
                        <tr className="row-edit">
                          <td colSpan={6}>
                            <ChangePriceForm
                              row={r}
                              branch={branch}
                              onDone={() => setEditing(null)}
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
      ) : (
        <TypeNotesPanel canManage={canManage} />
      )}
    </>
  );
}
