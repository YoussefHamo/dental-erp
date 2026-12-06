import { Navigate, Outlet, useLocation } from "react-router-dom";

import { t } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { BranchProvider } from "../branchContext";
import { Rail } from "./Rail";
import { TopBar } from "./TopBar";

export function AppShell() {
  const me = useMe();
  const { pathname } = useLocation();
  if (me.isPending) return <div className="page" role="status">{t("common.loading")}</div>;
  if (me.isError) {
    return (
      <div className="page" role="alert">
        <p>{t("session.loading_error")}</p>
        <button className="btn btn--secondary" type="button" onClick={() => void me.refetch()}>
          {t("common.retry")}
        </button>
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
    <BranchProvider branches={me.data.branches} defaultBranchId={me.data.default_branch_id ?? null}>
      <div className="app">
        <Rail />
        <div className="app__main">
          <TopBar />
          <main className="page">
            <Outlet />
          </main>
        </div>
      </div>
    </BranchProvider>
  );
}
