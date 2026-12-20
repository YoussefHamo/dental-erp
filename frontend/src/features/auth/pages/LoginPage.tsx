import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";

import { Button } from "../../../design-system/Button";
import { ErrorBanner } from "../../../design-system/ErrorBanner";
import { t } from "../../../i18n";
import logoUrl from "../../../img/logo.jpg";
import { useLogin } from "../hooks";

const loginSchema = z.object({
  identifier: z.string().trim().min(1, t("requiredField")),
  password: z.string().min(1, t("requiredField")),
});

type LoginFormValues = z.infer<typeof loginSchema>;

export function LoginPage() {
  const navigate = useNavigate();
  const loginMutation = useLogin();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { identifier: "", password: "" },
  });

  useEffect(() => {
    document.title = `${t("loginTitle")} — ${t("appName")}`;
  }, []);

  const onSubmit = handleSubmit((values) => {
    loginMutation.mutate(values, {
      onSuccess: () => navigate("/appointments", { replace: true }),
    });
  });

  return (
    <main className="login-shell">
      <form className="card login-card" onSubmit={onSubmit} noValidate>
        <div className="login-brand">
          <img src={logoUrl} alt={t("appName")} />
          <div>
            <h1>{t("appName")}</h1>
            <p>{t("appSubtitle")}</p>
          </div>
        </div>

        {loginMutation.isError ? <ErrorBanner error={loginMutation.error} /> : null}

        <div className="field">
          <label htmlFor="login-identifier">{t("loginIdentifier")}</label>
          <input
            id="login-identifier"
            className="input"
            type="text"
            autoComplete="username"
            placeholder={t("loginIdentifierPlaceholder")}
            aria-invalid={Boolean(errors.identifier)}
            {...register("identifier")}
          />
          {errors.identifier ? (
            <span className="field-error">{errors.identifier.message}</span>
          ) : null}
        </div>

        <div className="field">
          <label htmlFor="login-password">{t("loginPassword")}</label>
          <input
            id="login-password"
            className="input"
            type="password"
            autoComplete="current-password"
            aria-invalid={Boolean(errors.password)}
            {...register("password")}
          />
          {errors.password ? <span className="field-error">{errors.password.message}</span> : null}
        </div>

        <Button type="submit" variant="primary" disabled={loginMutation.isPending}>
          {loginMutation.isPending ? t("loginSubmitting") : t("loginSubmit")}
        </Button>
      </form>
    </main>
  );
}
