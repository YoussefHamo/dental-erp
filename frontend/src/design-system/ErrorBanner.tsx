import { t } from "../i18n";
import { ApiError } from "../lib/http";
import { Button } from "./Button";

interface ErrorBannerProps {
  error: unknown;
  onRetry?: () => void;
}

export function ErrorBanner({ error, onRetry }: ErrorBannerProps) {
  const message =
    error instanceof ApiError
      ? error.message
      : error instanceof Error && error.message
        ? error.message
        : t("genericError");
  const traceId = error instanceof ApiError ? error.traceId : "";

  return (
    <div className="banner-error" role="alert">
      <div>
        <div>{message}</div>
        {traceId ? (
          <div className="small">
            {t("traceLabel")}: <span className="bidi-ltr">{traceId}</span>
          </div>
        ) : null}
      </div>
      {onRetry ? (
        <Button size="sm" onClick={onRetry}>
          {t("retry")}
        </Button>
      ) : null}
    </div>
  );
}
