import { Navigate, Outlet } from "react-router-dom";

import { t } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { BranchProvider } from "../branchContext";
import { Rail } from "./Rail";
import { TopBar } from "./TopBar";

export function AppShell() {
  const me = useMe();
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
  return (
    <BranchProvider branches={me.data.branches}>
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
