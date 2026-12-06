import { Link } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { clockFromIso } from "../../../lib/clock";
import { formatShortDate } from "../../../lib/format";
import { notificationIcon, notificationLink, type NotificationRow } from "../notice";

/** One notice: its icon (only when its kind says something), the title, the reason and, on a line
 *  of their own, the date and the 12-hour time. Unread differs from read by a bar, a dot, a heavier
 *  title and a brighter surface, never by colour alone. The mark-read control is a sibling of the
 *  link, not inside it, so one card never holds two nested interactive elements. */
export function NotificationCard({
  row,
  onOpen,
  onMarkRead,
  marking,
}: {
  row: NotificationRow;
  onOpen: () => void;
  onMarkRead: () => void;
  marking: boolean;
}) {
  const to = notificationLink(row);
  const icon = notificationIcon(row);
  const when = new Date(row.created_at);
  const body = (
    <>
      {icon && (
        <span className="notif-card__icon">
          <Icon name={icon} />
        </span>
      )}
      <span className="notif-card__text">
        <span className="notif-card__title">
          {!row.read && (
            <span className="notif-card__dot" role="img" aria-label={t("notifications.unread_one")} />
          )}
          {row.title_ar}
        </span>
        {row.body_ar && <span className="notif-card__reason">{row.body_ar}</span>}
        <time className="notif-card__meta" dateTime={row.created_at}>
          <span className="date">{formatShortDate(when)}</span> <span className="num">{clockFromIso(row.created_at)}</span>
        </time>
      </span>
    </>
  );
  return (
    <li className={`notif-card ${row.read ? "notif-card--read" : "notif-card--unread"}`}>
      {to ? (
        <Link className="notif-card__main" to={to} onClick={onOpen}>
          {body}
        </Link>
      ) : (
        <button className="notif-card__main" type="button" onClick={onOpen}>
          {body}
        </button>
      )}
      {!row.read && (
        <button className="notif-card__mark" type="button" disabled={marking} onClick={onMarkRead}>
          <Icon name="check" />
          {t("notifications.mark_read")}
        </button>
      )}
    </li>
  );
}
