import { useState } from "react";
import { Navigate } from "react-router-dom";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { formatPhone } from "../../patients/validation";
import { useBranches, useSaveBranch } from "../hooks";
import type { BranchRow } from "../types";

/** code, name, address, phone: what a branch is (BRANCHES in the spec names no working hours). */
function BranchForm({ branch, onDone }: { branch?: BranchRow; onDone: () => void }) {
  const save = useSaveBranch(branch?.id);
  const [code, setCode] = useState(branch?.code ?? "");
  const [nameAr, setNameAr] = useState(branch?.name_ar ?? "");
  const [nameEn, setNameEn] = useState(branch?.name_en ?? "");
  const [address, setAddress] = useState(branch?.address ?? "");
  const [phone, setPhone] = useState(branch?.phone ?? "");
  const [msg, setMsg] = useState("");

  const submit = () => {
    if (!nameAr.trim()) return setMsg(t("br.err.name"));
    if (!branch && !/^[A-Z]{2}$/.test(code.trim())) return setMsg(t("br.err.code"));
    setMsg("");
    const body = {
      name_ar: nameAr.trim(),
      name_en: nameEn.trim(),
      address: address.trim(),
      phone: phone.trim(),
    };
    save.mutate(branch ? body : { ...body, code: code.trim() }, {
      onSuccess: onDone,
      onError: (err) => setMsg(err instanceof ApiError ? err.message : t("br.err.generic")),
    });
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
        {!branch && (
          <div className="field">
            <label className="field__label" htmlFor="br-code">
              {t("br.code")}
              <span className="req" aria-hidden="true">
                *
              </span>
            </label>
            <input
              className="input input--num ltr"
              id="br-code"
              maxLength={2}
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="MI"
              autoComplete="off"
            />
          </div>
        )}
        <div className="field">
          <label className="field__label" htmlFor="br-name-ar">
            {t("br.name")}
            <span className="req" aria-hidden="true">
              *
            </span>
          </label>
          <input
            className="input"
            id="br-name-ar"
            value={nameAr}
            onChange={(e) => setNameAr(e.target.value)}
            autoComplete="off"
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="br-name-en">
            {t("br.name_en")}
          </label>
          <input
            className="input ltr"
            id="br-name-en"
            value={nameEn}
            onChange={(e) => setNameEn(e.target.value)}
            autoComplete="off"
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="br-address">
            {t("br.address")}
          </label>
          <input
            className="input"
            id="br-address"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            autoComplete="off"
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="br-phone">
            {t("br.phone")}
          </label>
          <input
            className="input input--num"
            id="br-phone"
            inputMode="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            autoComplete="off"
          />
        </div>
      </div>
      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button className="btn btn--secondary" type="submit" disabled={save.isPending}>
          {t("br.save")}
        </button>
        <button className="btn btn--ghost" type="button" onClick={onDone}>
          {t("br.cancel")}
        </button>
      </div>
    </form>
  );
}

/** Stopping a branch closes it to new work: the confirmation says what stops, and why is recorded. */
function StopBranch({ branch, onDone }: { branch: BranchRow; onDone: () => void }) {
  const save = useSaveBranch(branch.id);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState("");

  if (!branch.is_active) {
    return (
      <div className="pt-form__actions">
        <button
          className="btn btn--secondary btn--sm"
          type="button"
          disabled={save.isPending}
          onClick={() => save.mutate({ is_active: true }, { onSuccess: onDone })}
        >
          {t("br.activate")}
        </button>
        {save.isError && (
          <p className="field__error" role="alert">
            {t("br.err.generic")}
          </p>
        )}
      </div>
    );
  }

  if (!open) {
    return (
      <div className="pt-form__actions">
        <button className="btn btn--danger btn--sm" type="button" onClick={() => setOpen(true)}>
          {t("br.deactivate")}
        </button>
      </div>
    );
  }

  return (
    <div className="pt-form">
      <p className="caption">{t("br.deactivate_confirm")}</p>
      <div className="field">
        <label className="field__label" htmlFor={`br-reason-${branch.id}`}>
          {t("br.reason")}
          <span className="req" aria-hidden="true">
            *
          </span>
        </label>
        <input
          className="input"
          id={`br-reason-${branch.id}`}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder={t("br.reason_hint")}
          autoComplete="off"
        />
      </div>
      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button
          className="btn btn--danger btn--sm"
          type="button"
          disabled={save.isPending}
          onClick={() => {
            if (!reason.trim()) return setMsg(t("br.err.reason"));
            setMsg("");
            save.mutate(
              { is_active: false, reason: reason.trim() },
              { onSuccess: onDone, onError: () => setMsg(t("br.err.generic")) },
            );
          }}
        >
          {t("br.confirm_stop")}
        </button>
        <button
          className="btn btn--ghost btn--sm"
          type="button"
          onClick={() => {
            setOpen(false);
            setMsg("");
          }}
        >
          {t("br.cancel")}
        </button>
      </div>
    </div>
  );
}

export function BranchesPage() {
  const me = useMe().data;
  const perms = me?.permissions ?? [];
  const canRead = perms.includes("branches.read");
  const canManage = perms.includes("branches.manage");
  const list = useBranches(canRead);
  const [selected, setSelected] = useState<number | "new" | null>(null);

  if (me && !canRead) return <Navigate to="/" replace />;

  const branches = list.data ?? [];
  const branch = typeof selected === "number" ? branches.find((b) => b.id === selected) : undefined;

  return (
    <main className="page">
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("br.title")}</h1>
          <p className="page-head__sub">{t("br.sub")}</p>
        </div>
        <div className="spacer" />
        {canManage && (
          <button
            className="btn btn--glass btn--sm"
            type="button"
            onClick={() => setSelected("new")}
          >
            {t("br.add")}
          </button>
        )}
      </div>

      <div className="card">
        {list.isError && (
          <div className="card__body">
            <p className="field__error" role="alert">
              {t("br.error")}
            </p>
            <button
              className="btn btn--secondary btn--sm"
              type="button"
              onClick={() => void list.refetch()}
            >
              {t("common.retry")}
            </button>
          </div>
        )}
        {list.isPending && <p className="card__body caption muted">{t("common.loading")}</p>}
        {!list.isPending && !list.isError && (
          <div className="lines-scroll">
            <table className="lines">
              <thead>
                <tr>
                  <th>{t("br.code")}</th>
                  <th>{t("br.name")}</th>
                  <th>{t("br.address")}</th>
                  <th>{t("br.phone")}</th>
                  <th>{t("br.status")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {branches.length === 0 && (
                  <tr>
                    <td colSpan={6} className="muted">
                      {t("br.empty")}
                    </td>
                  </tr>
                )}
                {branches.map((b) => (
                  <tr key={b.id} aria-selected={selected === b.id}>
                    <td>
                      <span className="num ltr">{b.code}</span>
                    </td>
                    <td>
                      <b>{b.name_ar}</b>
                      {b.name_en && (
                        <div className="caption muted">
                          <span className="ltr">{b.name_en}</span>
                        </div>
                      )}
                    </td>
                    <td>{b.address || "—"}</td>
                    <td>
                      <span className="num">{b.phone ? formatPhone(b.phone) : "—"}</span>
                    </td>
                    <td>
                      <span className={`pill ${b.is_active ? "pill--success" : "pill--neutral"}`}>
                        <span className="pill__dot" />
                        {b.is_active ? t("br.active") : t("br.inactive")}
                      </span>
                    </td>
                    <td>
                      {canManage && (
                        <button
                          className="btn btn--secondary btn--sm"
                          type="button"
                          onClick={() => setSelected(b.id)}
                        >
                          {t("br.edit")}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selected === "new" && canManage && (
        <div className="card" style={{ marginTop: "var(--space-4)" }}>
          <div className="card__head">
            <div className="card__title">{t("br.add")}</div>
          </div>
          <div className="card__body">
            <BranchForm onDone={() => setSelected(null)} />
          </div>
        </div>
      )}

      {branch && canManage && (
        <div className="card" style={{ marginTop: "var(--space-4)" }}>
          <div className="card__head">
            <div className="card__title">
              {t("br.edit")} · {branch.name_ar}
            </div>
          </div>
          <div className="card__body">
            <BranchForm
              key={`${branch.id}-${branch.address}-${branch.phone}-${branch.name_ar}`}
              branch={branch}
              onDone={() => undefined}
            />
            <StopBranch
              key={`stop-${branch.id}-${branch.is_active}`}
              branch={branch}
              onDone={() => undefined}
            />
          </div>
        </div>
      )}
      {!canManage && !list.isPending && (
        <p className="caption muted" style={{ marginTop: "var(--space-4)" }}>
          {t("br.manage_only")}
        </p>
      )}
    </main>
  );
}
