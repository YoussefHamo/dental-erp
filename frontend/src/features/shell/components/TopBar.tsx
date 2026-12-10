import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { formatLongDate } from "../../../lib/format";
import { useLogout, useMe } from "../../auth/hooks";
import { useNotifications } from "../../notifications/hooks";
import { BranchSwitcher } from "./BranchSwitcher";

function initials(name: string): string {
  return name.trim().split(/\s+/).slice(0, 2).map((p) => p.charAt(0)).join(" ");
}

export function TopBar({ navOpen = false, onOpenNav }: { navOpen?: boolean; onOpenNav?: () => void }) {
  const me = useMe().data;
  const logout = useLogout();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const notices = useNotifications();
  const unread = notices.data?.pages[0]?.unread ?? 0;
  const [q, setQ] = useState("");
  const [searching, setSearching] = useState(false);
  const [userOpen, setUserOpen] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const userRoot = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (searching) field.current?.focus();
  }, [searching]);

  useEffect(() => {
    if (!userOpen) return;
    const onDown = (e: MouseEvent) => {
      if (userRoot.current && !userRoot.current.contains(e.target as Node)) setUserOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setUserOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [userOpen]);

  const onPatientsSearch = pathname === "/patients";
  const canSearch = (me?.permissions.includes("patients.read") ?? false) && !onPatientsSearch;
  const search = (e: FormEvent) => {
    e.preventDefault();
    setSearching(false);
    navigate(q.trim() ? `/patients?q=${encodeURIComponent(q.trim())}` : "/patients");
  };
  return (
    <header className={searching ? "topbar is-searching" : "topbar"}>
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
        <button
          className="icon-btn topbar__search-btn"
          type="button"
          aria-label={t("shell.search_label")}
          aria-expanded={searching}
          onClick={() => setSearching(true)}
        >
          <Icon name="search" />
        </button>
      )}
      {canSearch && (
        <form className="topbar__search input-group" role="search" onSubmit={search}>
          <Icon name="search" />
          <input
            ref={field}
            className="input"
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") setSearching(false);
            }}
            aria-label={t("shell.search_label")}
            placeholder={t("shell.search_placeholder")}
          />
          <button
            className="icon-btn icon-btn--sm topbar__search-close"
            type="button"
            aria-label={t("common.close")}
            onClick={() => setSearching(false)}
          >
            <Icon name="x" />
          </button>
        </form>
      )}
      <div className="spacer" />
      <span className="caption muted">
        {t("shell.today")} <span className="date">{formatLongDate(new Date())}</span>
      </span>
      <div className="divider-v u-h22" />
      <Link
        className="icon-btn bell-wrap"
        to="/notifications"
        aria-label={unread > 0 ? `${t("nav.notifications")} (${unread})` : t("nav.notifications")}
        title={t("nav.notifications")}
      >
        <Icon name="bell" />
        {unread > 0 && <span className="bell-wrap__dot" aria-hidden="true" />}
      </Link>
      {me && (
        <div className="user-menu-wrap" ref={userRoot}>
          <button
            type="button"
            className="topbar__user"
            aria-label={t("shell.user_menu")}
            aria-haspopup="menu"
            aria-expanded={userOpen}
            onClick={() => setUserOpen((v) => !v)}
          >
            <span className="avatar">{initials(me.full_name)}</span>
            <span>
              <span className="topbar__user-name">{me.full_name}</span>
              <br />
              <span className="topbar__user-role">{me.role.name_ar}</span>
            </span>
            <Icon name="chevron-down" className="u-chev" />
          </button>
          {userOpen && (
            <div className="user-menu" role="menu" aria-label={t("shell.user_menu")}>
              <Link
                className="user-menu__item"
                role="menuitem"
                to="/password"
                onClick={() => setUserOpen(false)}
              >
                <Icon name="lock" />
                <span>{t("shell.change_password")}</span>
              </Link>
              <button
                className="user-menu__item"
                role="menuitem"
                type="button"
                disabled={logout.isPending}
                onClick={() => {
                  setUserOpen(false);
                  logout.mutate();
                }}
              >
                <Icon name="arrow-start" className="flip-rtl" />
                <span>{t("shell.logout")}</span>
              </button>
            </div>
          )}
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
