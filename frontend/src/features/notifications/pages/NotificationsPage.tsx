import { Link } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { clockFromIso } from "../../../lib/clock";
import { formatShortDate } from "../../../lib/format";
import { useBranch } from "../../shell/branchContext";
import { useLiveSignal } from "../../../lib/live";
import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { notificationKeys, notificationLink } from "../api";
import { useMarkNotificationRead, useNotifications } from "../hooks";
import { LoadError } from "../../../design-system/LoadError";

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

  const rows = query.data?.results ?? [];
  const unread = query.data?.unread ?? 0;

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("notifications.title")}</h1>
          <p className="page-head__sub">
            {unread > 0 ? t("notifications.unread").replace("%s", String(unread)) : t("notifications.none_unread")}
          </p>
        </div>
      </div>

      <div className="card">
        {query.isPending && (
          <p className="caption muted pt-pad" role="status">
            {t("common.loading")}
          </p>
        )}
        {query.isError && (
          <div className="pt-pad" role="alert">
            <LoadError
              error={query.error}
              message={t("notifications.error")}
              onRetry={() => void query.refetch()}
              small
              muted={false}
            />
          </div>
        )}
        {query.isSuccess && rows.length === 0 && (
          <p className="caption muted pt-pad" role="status">
            {t("notifications.empty")}
          </p>
        )}
        {rows.length > 0 && (
          <ul className="notif-list">
            {rows.map((row) => {
              const to = notificationLink(row);
              const body = (
                <>
                  <span className="notif-list__title">{row.title_ar}</span>
                  {row.body_ar && <span className="notif-list__body">{row.body_ar}</span>}
                  <span className="notif-list__time">
                    <span className="date">{formatShortDate(new Date(row.created_at))}</span>{" "}
                    <span className="num">{clockFromIso(row.created_at)}</span>
                  </span>
                </>
              );
              const onClick = () => {
                if (!row.read) markRead.mutate(row.id);
              };
              return (
                <li key={row.id} className={row.read ? "notif-row" : "notif-row notif-row--unread"}>
                  {to ? (
                    <Link className="notif-row__link" to={to} onClick={onClick}>
                      {body}
                    </Link>
                  ) : (
                    <button className="notif-row__link" type="button" onClick={onClick}>
                      {body}
                    </button>
                  )}
                  {!row.read && (
                    <span className="notif-row__dot" aria-label={t("notifications.unread_one")}>
                      <Icon name="bell" />
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </>
  );
}
