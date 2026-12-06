import type { ReactNode } from "react";

import { t } from "../../../i18n";

/** A list that could not be loaded. Two rules live here, so a screen cannot forget either of them:
 *  the person is told the load failed and given a way to try again, and the empty state is never
 *  drawn in its place (Youssef, 6 Dec: an error must not be replaced by an empty state). */
export function LoadFailed({ failed, onRetry, message }: { failed: boolean; onRetry?: () => void; message?: string }) {
  if (!failed) return null;
  return (
    <div className="card__body" data-testid="load-failed">
      <p className="field__error" role="alert">{message ?? t("common.generic_error")}</p>
      {onRetry && (
        <button className="btn btn--secondary btn--sm" type="button" onClick={onRetry}>
          {t("common.retry")}
        </button>
      )}
    </div>
  );
}

/** The empty state of a list. Renders nothing when the load failed, which is the whole point:
 *  "nothing here" is a claim a screen may only make when it knows. */
export function EmptyState({ failed, children }: { failed: boolean; children: ReactNode }) {
  if (failed) return null;
  return <>{children}</>;
}
