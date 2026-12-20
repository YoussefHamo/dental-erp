import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";

import { Button } from "../../../design-system/Button";
import { t } from "../../../i18n";
import logoUrl from "../../../img/logo.jpg";
import { useLogout } from "../hooks";
import { hasPerm, type UserInfo } from "../types";

interface AppShellProps {
  user: UserInfo;
  branchId: number;
  onBranchChange: (branchId: number) => void;
  children: ReactNode;
}

export function AppShell({ user, branchId, onBranchChange, children }: AppShellProps) {
  const logout = useLogout();
  const canSettings = hasPerm(user, "appointments.settings");

  return (
    <div>
      <header className="topbar">
        <div style={{ display: "flex", alignItems: "center", gap: "16px", flexWrap: "wrap" }}>
          <NavLink to="/appointments" className="topbar-brand">
            <img src={logoUrl} alt={t("appName")} />
            <span>{t("appName")}</span>
          </NavLink>
          <nav className="topbar-nav" aria-label={t("appSubtitle")}>
            <NavLink
              to="/appointments"
              className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
            >
              {t("navAppointments")}
            </NavLink>
            {canSettings ? (
              <NavLink
                to="/settings/schedule"
                className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
              >
                {t("navSettings")}
              </NavLink>
            ) : null}
          </nav>
        </div>

        <div className="topbar-end">
          <label htmlFor="branch-switch" className="muted">
            {t("branchLabel")}
          </label>
          <select
            id="branch-switch"
            className="select"
            style={{ width: "auto", minWidth: "130px" }}
            value={branchId}
            onChange={(ev) => onBranchChange(Number(ev.target.value))}
          >
            {user.branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name_ar} ({b.code})
              </option>
            ))}
          </select>
          <span className="muted">{user.full_name}</span>
          <Button
            size="sm"
            variant="ghost"
            disabled={logout.isPending}
            onClick={() => logout.mutate()}
          >
            {t("logout")}
          </Button>
        </div>
      </header>

      <main>{children}</main>
    </div>
  );
}
