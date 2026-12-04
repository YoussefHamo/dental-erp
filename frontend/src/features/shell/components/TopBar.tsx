import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { formatLongDate } from "../../../lib/format";
import { useLogout, useMe } from "../../auth/hooks";
import { BranchSwitcher } from "./BranchSwitcher";

function initials(name: string): string {
  return name.trim().split(/\s+/).slice(0, 2).map((p) => p.charAt(0)).join("");
}

export function TopBar() {
  const me = useMe().data;
  const logout = useLogout();
  return (
    <header className="topbar">
      <BranchSwitcher />
      <div className="spacer" />
      <span className="caption muted">
        {t("shell.today")} <span className="num">{formatLongDate(new Date())}</span>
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
