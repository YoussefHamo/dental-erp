import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useNavigate } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import adUrl from "../../../img/aljawhara-ad.jpg";
import { useLogin, useMe } from "../hooks";
import { loginSchema, type LoginValues } from "../schema";

function bannerFor(error: ApiError): string {
  switch (error.code) {
    case "invalid_credentials":
      return t("login.error.invalid");
    case "account_locked":
      return t("login.error.locked");
    case "rate_limited":
      return t("login.error.rate");
    case "network_error":
      return t("login.error.network");
    default:
      return t("login.error.generic");
  }
}

export function LoginPage() {
  const me = useMe();
  const navigate = useNavigate();
  const login = useLogin();
  const [showPw, setShowPw] = useState(false);
  const [banner, setBanner] = useState<{ text: string; traceId: string } | null>(null);

  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { identifier: "", password: "" },
  });

  // The prototype styles the page via body.login-body (full-viewport centring).
  useEffect(() => {
    document.body.classList.add("login-body");
    return () => document.body.classList.remove("login-body");
  }, []);

  if (me.data) return <Navigate to="/" replace />;

  const onSubmit = (values: LoginValues) => {
    setBanner(null);
    login.mutate(values, {
      onSuccess: () => navigate("/", { replace: true }),
      onError: (error) => {
        // Server field errors map back onto the fields; anything else is the banner.
        const fieldKeys = Object.keys(error.fieldErrors).filter((k) => k in values);
        if (error.code === "validation_error" && fieldKeys.length > 0) {
          for (const key of fieldKeys) {
            const msg = error.fieldErrors[key]?.[0];
            if (msg) setError(key as keyof LoginValues, { message: msg });
          }
          return;
        }
        setBanner({ text: bannerFor(error), traceId: error.traceId });
      },
    });
  };

  const pending = login.isPending;

  return (
    <main className="login">
      <section className="login__form">
        <div className="login__env">
          <span>{t("login.env_portal")}</span>
          <span className="login__env-sep" />
          <span>{t("app.name")}</span>
        </div>

        <h1 className="login__title">{t("login.title")}</h1>
        <p className="login__lead">{t("login.lead")}</p>

        {banner && (
          <div className="login__alert" role="alert">
            <Icon name="alert" />
            <div className="login__alert-body">
              <span>{banner.text}</span>
              {banner.traceId && (
                <span className="caption muted login__alert-trace">
                  {t("common.trace")}: <span className="ltr">{banner.traceId}</span>
                </span>
              )}
            </div>
          </div>
        )}

        <form className="login__fields" onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="identifier">
              {t("login.identifier")}
            </label>
            <div className="input-group">
              <Icon name="user" />
              <input
                className="input"
                id="identifier"
                type="text"
                autoComplete="username"
                placeholder={t("login.identifier")}
                dir="auto"
                aria-invalid={errors.identifier ? true : undefined}
                aria-describedby={errors.identifier ? "identifier-err" : undefined}
                {...register("identifier")}
              />
            </div>
            {errors.identifier && (
              <span className="field__error" id="identifier-err">
                {errors.identifier.message}
              </span>
            )}
          </div>

          <div className="field">
            <label className="field__label" htmlFor="password">
              {t("login.password")}
            </label>
            <div className="input-group">
              <Icon name="lock" />
              <input
                className="input"
                id="password"
                type={showPw ? "text" : "password"}
                autoComplete="current-password"
                placeholder="••••••••"
                dir="ltr"
                aria-invalid={errors.password ? true : undefined}
                aria-describedby={errors.password ? "password-err" : undefined}
                {...register("password")}
              />
              <button
                className="icon-btn icon-btn--sm pw-toggle"
                type="button"
                onClick={() => setShowPw((v) => !v)}
                aria-label={showPw ? t("login.hide_password") : t("login.show_password")}
                title={showPw ? t("login.hide_password") : t("login.show_password")}
              >
                <Icon name={showPw ? "eye-off" : "eye"} />
              </button>
            </div>
            {errors.password && (
              <span className="field__error" id="password-err">
                {errors.password.message}
              </span>
            )}
          </div>

          <div className="login__meta">
            <span className="caption muted">{t("login.forgot")}</span>
          </div>

          <button
            className="btn btn--glass btn--lg btn--block login__submit"
            type="submit"
            disabled={pending}
            aria-busy={pending}
          >
            <span>{pending ? t("login.submitting") : t("login.submit")}</span>
            <Icon name="arrow-start" className="flip-rtl" />
          </button>
        </form>

        <p className="login__foot">
          <Icon name="lock" />
          <span>{t("login.foot")}</span>
        </p>
      </section>

      <aside className="login__brand">
        <div className="login__poster">
          <figure className="login__ad">
            <img src={adUrl} width={1170} height={640} alt={t("login.ad_alt")} />
          </figure>
          <div className="login__facts">
            <div className="login__fact">
              <span className="login__fact-key">
                <Icon name="clock" /> {t("login.facts.hours")}
              </span>
              <span className="login__fact-val">
                {t("login.facts.hours_val")}
              </span>
            </div>
            <div className="login__fact">
              <span className="login__fact-key">
                <Icon name="grid" /> {t("login.facts.branches")}
              </span>
              <span className="login__fact-val">
                {t("login.facts.branches_val")}
              </span>
            </div>
          </div>
        </div>
        <div className="login__brand-foot">{t("login.brand_foot")}</div>
      </aside>
    </main>
  );
}
