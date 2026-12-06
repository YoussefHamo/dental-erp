import { ApiError } from "../lib/http";
import { t } from "../i18n";

/** A screen that did not load, and the one refusal that is not a failure.
 *
 *  A 403 means the screen is not this person's to read: it says so and offers no retry, because
 *  pressing it again cannot change the answer. Anything else keeps the retry - a network blip or a
 *  slow query may well work on the second try (Main, 6 Dec).
 */
export function LoadError({
  error,
  message,
  onRetry,
  forbidden,
  small = false,
  muted = true,
}: {
  error: unknown;
  /** What went wrong, in the words the screen would use for it. */
  message: string;
  onRetry: () => void;
  /** The refusal, when this screen has its own wording for it. */
  forbidden?: string;
  small?: boolean;
  muted?: boolean;
}) {
  const refused =
    error instanceof ApiError && (error.status === 403 || error.code === "permission_denied");
  if (refused) {
    // The refusal announces once too: the screen no longer wraps LoadError in its own alert.
    return <p className={muted ? "muted" : undefined} role="alert">{forbidden ?? t("common.forbidden")}</p>;
  }
  return (
    <>
      {/* role=alert so every screen that already uses LoadError announces the failure, instead of
          showing a quiet line a screen reader never hears (audit, 6 Dec). */}
      <p className={muted ? "muted" : undefined} role="alert">{message}</p>
      <button
        className={`btn btn--secondary${small ? " btn--sm" : ""}`}
        type="button"
        onClick={onRetry}
      >
        {t("common.retry")}
      </button>
    </>
  );
}
