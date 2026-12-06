import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { formatLongDate } from "../../../lib/format";
import { useLogout, useMe } from "../../auth/hooks";
import { BranchSwitcher } from "./BranchSwitcher";

function initials(name: string): string {
  return name.trim().split(/\s+/).slice(0, 2).map((p) => p.charAt(0)).join("");
}

export function TopBar({ navOpen = false, onOpenNav }: { navOpen?: boolean; onOpenNav?: () => void }) {
  const me = useMe().data;
  const logout = useLogout();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const canSearch = me?.permissions.includes("patients.read") ?? false;
  const search = (e: FormEvent) => {
    e.preventDefault();
    navigate(q.trim() ? `/patients?q=${encodeURIComponent(q.trim())}` : "/patients");
  };
  return (
    <header className="topbar">
      {/* A phone has no room for the rail, so it opens from here. Hidden above 900px, where the
          rail is already on the screen. */}
      <button
        className="icon-btn topbar__menu"
        type="button"
        aria-label={t("nav.open")}
        aria-expanded={navOpen}
        aria-controls="app-rail"
        onClick={onOpenNav}
      >
        <Icon name="menu" />
      </button>
      <BranchSwitcher />
      {canSearch && (
        <form className="topbar__search input-group" role="search" onSubmit={search}>
          <Icon name="search" />
          <input
            className="input"
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label={t("shell.search_label")}
            placeholder={t("shell.search_placeholder")}
          />
        </form>
      )}
      <div className="spacer" />
      <span className="caption muted">
        {t("shell.today")} <span className="date">{formatLongDate(new Date())}</span>
      </span>
      <div className="divider-v u-h22" />
      {me && (
        <div className="topbar__user" aria-label={t("shell.user_menu")}>
          <span className="avatar">{initials(me.full_name)}</span>
          <span>
            <span className="topbar__user-name">{me.full_name}</span>
            <br />
            <span className="topbar__user-role">{me.role.name_ar}</span>
          </span>
        </div>
      )}
      <button
        className="icon-btn"
        type="button"
        aria-label={t("shell.logout")}
        title={t("shell.logout")}
        disabled={logout.isPending}
        onClick={() => logout.mutate()}
      >
        <Icon name="arrow-start" className="flip-rtl" />
      </button>
    </header>
  );
}
