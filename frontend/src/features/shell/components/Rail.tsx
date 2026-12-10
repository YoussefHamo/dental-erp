import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { NavLink } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t, type MessageKey } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { useRefundQueue, useShifts } from "../../billing/hooks";
import { useUndoQueue } from "../../chart/hooks";
import { notificationKeys } from "../../notifications/notice";
import { useNotifications } from "../../notifications/hooks";
import { useLiveSignal } from "../../../lib/live";
import { useBranch } from "../branchContext";
import logoUrl from "../../../img/logo.jpg";

interface Item {
  label: MessageKey;
  icon: string;
  to?: string;
  needs?: string;
  /** Any one of these is enough: a screen two different powers reach from their own side. */
  anyOf?: string[];
}
const GROUPS: { label: MessageKey; items: Item[] }[] = [
  { label: "nav.group.daily", items: [
    { label: "nav.home", icon: "grid", to: "/" },
    { label: "nav.appointments", icon: "calendar", to: "/appointments", needs: "appointments.read" },
    { label: "nav.patients", icon: "users", to: "/patients", needs: "patients.read" },
    { label: "nav.crm", icon: "phone", to: "/crm", anyOf: ["crm.callcentre", "crm.moderation", "crm.complaint_manage"] },
    { label: "nav.notifications", icon: "bell", to: "/notifications" },
  ] },
  { label: "nav.group.accounts", items: [
    { label: "nav.invoices", icon: "receipt", to: "/invoices", needs: "invoices.read" },
    { label: "nav.shift", icon: "wallet", to: "/shift", needs: "shifts.manage" },
    { label: "nav.shift_review", icon: "history", to: "/shift/review", needs: "shifts.review" },
    { label: "nav.approvals", icon: "shield", to: "/approvals", needs: "approvals.read" },
    { label: "nav.refunds", icon: "wallet", to: "/refunds", anyOf: ["payments.refund_approve", "payments.refund_execute"] },
    { label: "nav.undos", icon: "history", to: "/undos", needs: "chart.read" },
    { label: "nav.claims", icon: "wallet", to: "/claims", needs: "claims.read" },
  ] },
  { label: "nav.group.admin", items: [
    { label: "nav.inventory", icon: "box" },
    { label: "nav.reports", icon: "chart", to: "/reports", needs: "reports.read" },
    { label: "nav.prices", icon: "receipt", to: "/settings/prices", needs: "pricing.read" },
    { label: "nav.branches", icon: "grid", to: "/settings/branches", needs: "branches.read" },
    { label: "nav.settings", icon: "sliders", to: "/settings/companies", needs: "companies.read" },
    { label: "nav.permissions", icon: "sliders", to: "/settings/permissions", needs: "roles.manage" },
    { label: "nav.schedule", icon: "calendar", to: "/settings/appointments", needs: "schedule.manage" },
  ] },
];

export function Rail({ open = false, onNavigate }: { open?: boolean; onNavigate?: () => void }) {
  const permissions = useMe().data?.permissions ?? [];
  const { current } = useBranch();
  // A closed shift still waiting for a manager is visible from anywhere in the app.
  const pending = useShifts(
    permissions.includes("shifts.review") && current
      ? { branch: current.id, state: "pending", limit: 1 }
      : { branch: undefined },
  );
  const unreviewed = pending.data?.unreviewed ?? 0;
  // Undo requests waiting on this caller, visible from anywhere (spec 04).
  const undos = useUndoQueue(permissions.includes("chart.read"));
  const undoCount = (undos.data?.results ?? []).filter((r) => r.can_decide).length;
  // The bell: the caller's own notices, and the count the rail shows. The live signal is what
  // makes a new one land without a refresh; the sixty-second poll inside the hook is the net.
  const notices = useNotifications();
  const unread = notices.data?.pages[0]?.unread ?? 0;
  const live = useLiveSignal(current?.id);
  const qc = useQueryClient();
  useEffect(() => {
    if (live.notifications > 0) void qc.invalidateQueries({ queryKey: notificationKeys.all });
  }, [live.notifications, qc]);
  // Refund asks waiting on this caller, visible from anywhere (MONEY-RULES 39).
  const refunds = useRefundQueue(permissions.includes("payments.refund_approve"));
  const refundCount = (refunds.data?.results ?? []).filter((r) => r.can_decide).length;
  return (
    <aside id="app-rail" className={open ? "rail is-open" : "rail"}>
      <div className="rail__brand">
        <img className="rail__mark" src={logoUrl} width={36} height={36} alt="" />
        <div className="rail__brand-text">
          <span className="rail__brand-name">{t("app.name")}</span>
          <span className="rail__brand-sub">{t("app.name_en")}</span>
        </div>
      </div>
      <nav className="rail__nav" aria-label={t("nav.main")}>
        {GROUPS.map((g) => (
          <div key={g.label}>
            <div className="rail__group-label">{t(g.label)}</div>
            {g.items.map((i) =>
              i.to &&
              (!i.needs || permissions.includes(i.needs)) &&
              (!i.anyOf || i.anyOf.some((p) => permissions.includes(p))) ? (
                <NavLink key={i.label} className="nav-item" to={i.to} end={i.to === "/" || i.to === "/shift"} onClick={onNavigate}>
                  <Icon name={i.icon} />
                  <span>{t(i.label)}</span>
                  {i.to === "/shift/review" && unreviewed > 0 && (
                    <span className="nav-item__badge" aria-label={t("nav.shift_review_pending")}>
                      {unreviewed}
                    </span>
                  )}
                  {i.to === "/notifications" && unread > 0 && (
                    <span className="nav-item__badge" aria-label={t("nav.notifications_unread")}>
                      {unread}
                    </span>
                  )}
                  {i.to === "/refunds" && refundCount > 0 && (
                    <span className="nav-item__badge" aria-label={t("nav.refunds_pending")}>
                      {refundCount}
                    </span>
                  )}
                  {i.to === "/undos" && undoCount > 0 && (
                    <span className="nav-item__badge" aria-label={t("nav.undos_pending")}>
                      {undoCount}
                    </span>
                  )}
                </NavLink>
              ) : (
                // Unbuilt modules are disabled with a reason, never dead links (UI_UX.md).
                <span
                  key={i.label}
                  className="nav-item nav-item--disabled"
                  role="link"
                  aria-disabled="true"
                  title={i.to ? t("nav.not_built") : t("nav.soon")}
                >
                  <Icon name={i.icon} />
                  <span>{t(i.label)}</span>
                  {!i.to && <span className="nav-item__soon">{t("nav.soon")}</span>}
                </span>
              ),
            )}
          </div>
        ))}
      </nav>
    </aside>
  );
}
