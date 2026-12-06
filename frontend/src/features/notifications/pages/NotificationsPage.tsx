import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { useBranch } from "../../shell/branchContext";
import { useLiveSignal } from "../../../lib/live";
import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { notificationKeys } from "../notice";
import { NotificationCard } from "../components/NotificationCard";
import { useMarkAllNotificationsRead, useMarkNotificationRead, useNotifications } from "../hooks";
import { LoadError } from "../../../design-system/LoadError";
import { useLoadFailure } from "../../../design-system/useLoadFailure";

/** الإشعارات: what arrived, newest first, with the count that the bell in the rail shows.
 *
 * Youssef's own words (Main, 6 Dec): the notices have to land straight away. The live signal is
 * what makes that true - the stamp moves, this screen refetches - and the sixty-second poll stays
 * as the net for a signal that never arrives.
 */
export function NotificationsPage() {
  const { current } = useBranch();
  const query = useNotifications();
  const markRead = useMarkNotificationRead();
  const qc = useQueryClient();
  const live = useLiveSignal(current?.id);
  useEffect(() => {
    if (live.notifications > 0) void qc.invalidateQueries({ queryKey: notificationKeys.all });
  }, [live.notifications, qc]);

  const pages = query.data?.pages ?? [];
  const rows = pages.flatMap((p) => p.results);
  // The header count is the account's, from the server, not a count of what happens to be drawn:
  // with more notices than one page, a count of the page would contradict the badge.
  const unread = pages[0]?.unread ?? 0;
  const markAll = useMarkAllNotificationsRead();
  // Kept through the retry, so the poll does not blink the failure off and back (audit, 6 Dec).
  const fail = useLoadFailure(query);

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1 className="page-head__title">{t("notifications.title")}</h1>
          <p className="page-head__sub">
            {/* "لا شيء جديد" is a claim about the list. With the read failed we do not know. */}
            {fail.failed
              ? t("notifications.error")
              : unread > 0
                ? t("notifications.unread").replace("%s", String(unread))
                : t("notifications.none_unread")}
          </p>
        </div>
        {unread > 0 && (
          <div className="page-head__actions">
            <button
              className="btn btn--glass"
              type="button"
              disabled={markAll.isPending}
              onClick={() => markAll.mutate()}
            >
              <Icon name="check" />
              {t("notifications.mark_all")}
            </button>
          </div>
        )}
      </div>

      {markAll.isError && (
        <p className="field__error" role="alert" data-testid="mark-all-error">{t("notifications.mark_all_failed")}</p>
      )}

      <div className="notif-page">
        {query.isPending && !fail.failed && (
          <p className="caption muted notif-state" role="status">
            {t("common.loading")}
          </p>
        )}
        {fail.failed && rows.length > 0 && (
          // The cached notices are worth more than an error card, so they stay; the person only
          // needs to know the refresh failed (Main, 6 Dec).
          <p className="caption muted notif-state" role="status" data-testid="notif-stale">
            {t("notifications.stale")}
          </p>
        )}
        {fail.failed && rows.length === 0 && (
          <div className="notif-state">
            <LoadError
              error={fail.error}
              message={t("notifications.error")}
              onRetry={() => void query.refetch()}
              small
              muted={false}
            />
          </div>
        )}
        {query.isSuccess && rows.length === 0 && (
          <div className="notif-empty" role="status">
            <span className="notif-empty__icon">
              <Icon name="bell" />
            </span>
            <p className="notif-empty__title">{t("notifications.empty")}</p>
            <p className="notif-empty__hint">{t("notifications.empty_hint")}</p>
          </div>
        )}
        {rows.length > 0 && (
          <ul className="notif-list">
            {rows.map((row) => (
              <NotificationCard
                key={row.id}
                row={row}
                marking={markRead.isPending || markAll.isPending}
                onOpen={() => {
                  if (!row.read) markRead.mutate(row.id);
                }}
                onMarkRead={() => markRead.mutate(row.id)}
              />
            ))}
          </ul>
        )}
        {query.hasNextPage && (
          <div className="notif-more">
            <button
              className="btn btn--secondary"
              type="button"
              disabled={query.isFetchingNextPage}
              onClick={() => void query.fetchNextPage()}
            >
              {t("notifications.more")}
            </button>
          </div>
        )}
      </div>
    </>
  );
}
