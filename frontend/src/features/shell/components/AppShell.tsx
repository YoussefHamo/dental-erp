import { useEffect, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";

import { t } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { BranchProvider } from "../branchContext";
import { Rail } from "./Rail";
import { TopBar } from "./TopBar";
import { LoadError } from "../../../design-system/LoadError";

export function AppShell() {
  const me = useMe();
  const { pathname } = useLocation();
  // The rail is a column on a desk and a drawer on a phone. At 390 it was taking 216 of the 390
  // pixels and leaving the day 174, so under 900px it slides over the page instead and is opened
  // from the top bar. The state lives here because the button is in the top bar and the panel is
  // the rail; the media query is what decides whether the drawer rules apply at all.
  const [navOpen, setNavOpen] = useState(false);
  // The drawer closes on the link itself, not on the route changing: the pressed link is the thing
  // that has to take the panel away, and an effect watching the path would also close the drawer
  // for a navigation it had nothing to do with.
  useEffect(() => {
    if (!navOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setNavOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navOpen]);
  // The day view scrolls on a phone: its head, counters and chips are taller than the calendar it
  // leaves room for. Only that screen asks for it; the others keep the fixed page frame.
  const pageClass = pathname.startsWith("/appointments") ? "page page--scroll" : "page";
  if (me.isPending) return <div className="page" role="status">{t("common.loading")}</div>;
  if (me.isError) {
    return (
      <div className="page" role="alert">
        <LoadError
          error={me.error}
          message={t("session.loading_error")}
          onRetry={() => void me.refetch()}
          muted={false}
        />
      </div>
    );
  }
  if (!me.data) return <Navigate to="/login" replace />;
  // A temporary password stops here: the person replaces it before anything else. The nav is
  // not drawn until it is done - the server refuses every other endpoint anyway, so a live rail
  // would only offer doors that answer 403.
  if (me.data.must_change_password) {
    if (pathname !== "/password") return <Navigate to="/password" replace />;
    return (
      <div className="app app--gate">
        <div className="app__main">
          <main className="page page--gate">
            <Outlet />
          </main>
        </div>
      </div>
    );
  }
  return (
    <BranchProvider
      branches={me.data.branches}
      defaultBranchId={me.data.default_branch_id ?? null}
      allBranches={me.data.role.all_branches}
    >
      <div className="app">
        <Rail open={navOpen} onNavigate={() => setNavOpen(false)} />
        {navOpen && (
          <button
            className="rail-scrim"
            type="button"
            aria-label={t("nav.close")}
            onClick={() => setNavOpen(false)}
          />
        )}
        <div className="app__main">
          <TopBar navOpen={navOpen} onOpenNav={() => setNavOpen(true)} />
          <main className={pageClass}>
            <Outlet />
          </main>
        </div>
      </div>
    </BranchProvider>
  );
}
