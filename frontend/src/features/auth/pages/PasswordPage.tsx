import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useMe } from "../hooks";
import { useChangeOwnPassword } from "../../settings/hooks";

/** The person's own password. Also the screen a temporary password lands on at first sign-in. */
export function PasswordPage() {
  const me = useMe();
  const navigate = useNavigate();
  const change = useChangeOwnPassword();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [msg, setMsg] = useState("");
  const [done, setDone] = useState(false);

  const mustChange = me.data?.must_change_password ?? false;

  const submit = async () => {
    setMsg("");
    setDone(false);
    if (next !== again) {
      setMsg(t("pwd.mismatch"));
      return;
    }
    try {
      await change.mutateAsync({ current_password: current, new_password: next });
      setCurrent("");
      setNext("");
      setAgain("");
      setDone(true);
      await me.refetch();
      // The password is replaced, so the rest of the app is open: go there instead of leaving
      // the person on a form that has nothing left to do.
      navigate("/", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.code === "wrong_password") {
          setMsg(t("pwd.wrong_current"));
          return;
        }
        if (err.code === "same_password") {
          setMsg(t("pwd.same"));
          return;
        }
        const first = Object.values(err.fieldErrors)[0];
        if (first && first.length > 0) {
          setMsg(first.join("، "));
          return;
        }
        if (err.message) {
          setMsg(err.message);
          return;
        }
      }
      setMsg(t("perm.err.generic"));
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("pwd.title")}</h1>
          <p className="page-head__sub">{t("pwd.sub")}</p>
        </div>
      </div>

      {mustChange && (
        <p className="perm-warn" role="status">
          {t("pwd.must_change_banner")}
        </p>
      )}

      <div className="card">
        <div className="card__body">
          <form
            className="perm-form"
            onSubmit={(ev) => {
              ev.preventDefault();
              void submit();
            }}
            noValidate
          >
            <div className="field">
              <label className="field__label" htmlFor="pwd-current">
                {t("pwd.current")}
              </label>
              <input
                className="input"
                id="pwd-current"
                type="password"
                autoComplete="current-password"
                value={current}
                onChange={(e) => setCurrent(e.target.value)}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor="pwd-new">
                {t("pwd.new")}
              </label>
              <input
                className="input"
                id="pwd-new"
                type="password"
                autoComplete="new-password"
                value={next}
                onChange={(e) => setNext(e.target.value)}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor="pwd-again">
                {t("pwd.again")}
              </label>
              <input
                className="input"
                id="pwd-again"
                type="password"
                autoComplete="new-password"
                value={again}
                onChange={(e) => setAgain(e.target.value)}
              />
            </div>
            {msg && (
              <p className="field__error" role="alert">
                {msg}
              </p>
            )}
            {done && (
              <p className="perm-note" role="status">
                {t("pwd.done")}
              </p>
            )}
            <div className="pt-form__actions">
              <button
                className="btn btn--glass"
                type="submit"
                disabled={change.isPending || !current || !next}
              >
                {change.isPending ? t("perm.saving") : t("pwd.save")}
              </button>
            </div>
          </form>
        </div>
      </div>
    </>
  );
}
