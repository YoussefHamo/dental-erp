import { useState } from "react";
import { Navigate } from "react-router-dom";

import { t } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { useBranches, useCatalogue, useGrades, useRoles, useStaff } from "../hooks";
import { Panel } from "../../../design-system/Panel";
import { RoleForm } from "../components/RoleForm";
import { StaffEditor } from "../components/StaffEditor";
import { NewStaffForm } from "../components/NewStaffForm";
import type { RoleRow } from "../types";

function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="perm-skeleton" role="status" aria-label={t("common.loading")}>
      {Array.from({ length: rows }, (_, i) => (
        <div className="perm-skeleton__row" key={i} />
      ))}
    </div>
  );
}

function LoadError({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="card__body" role="alert">
      <p className="muted">{t("perm.load_error")}</p>
      <button className="btn btn--secondary btn--sm" type="button" onClick={onRetry}>
        {t("common.retry")}
      </button>
    </div>
  );
}

/** Settings → Permissions: the roles, and each person's role, branches and own overrides. */
export function PermissionsPage() {
  const me = useMe();
  const allowed = me.data?.permissions.includes("roles.manage") ?? false;
  const roles = useRoles(allowed);
  const catalogue = useCatalogue(allowed);
  const staff = useStaff(allowed);
  const branches = useBranches(allowed);
  const grades = useGrades(allowed);
  const [editingRole, setEditingRole] = useState<number | "new" | null>(null);
  const [editingStaff, setEditingStaff] = useState<number | null>(null);
  const [addingStaff, setAddingStaff] = useState(false);

  if (me.isPending) return <Loading rows={4} />;
  if (me.data && !allowed) {
    return <Navigate to="/" replace />;
  }

  const modules = catalogue.data?.modules ?? [];
  const roleRows = roles.data ?? [];
  const staffRows = staff.data ?? [];
  const branchRows = branches.data ?? [];
  const gradeRows = grades.data ?? [];
  const roleBeingEdited =
    editingRole === "new" ? undefined : roleRows.find((r) => r.id === editingRole);
  const staffBeingEdited = staffRows.find((s) => s.id === editingStaff) ?? undefined;

  const closePanels = () => {
    setEditingRole(null);
    setEditingStaff(null);
    setAddingStaff(false);
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("perm.title")}</h1>
          <p className="page-head__sub">{t("perm.sub")}</p>
        </div>
        <div className="spacer" />
        <button
          className="btn btn--glass btn--sm"
          type="button"
          onClick={() => {
            setEditingStaff(null);
            setEditingRole("new");
          }}
        >
          {t("perm.add_role")}
        </button>
      </div>

      <div className="card">
        <div className="card__head">
          <div>
            <div className="card__title">{t("perm.roles")}</div>
            <div className="card__sub">{t("perm.roles_hint")}</div>
          </div>
        </div>
        {roles.isPending ? (
          <Loading />
        ) : roles.isError ? (
          <LoadError onRetry={() => void roles.refetch()} />
        ) : roleRows.length === 0 ? (
          <div className="card__body muted">{t("perm.empty_roles")}</div>
        ) : (
          <table className="lines perm-table">
            <thead>
              <tr>
                <th>{t("perm.role")}</th>
                <th>{t("perm.role_code")}</th>
                <th>{t("perm.role_permissions")}</th>
                <th>{t("perm.users_count")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {roleRows.map((role: RoleRow) => (
                <tr key={role.id} aria-selected={editingRole === role.id}>
                  <td>
                    <b>{role.name_ar}</b>{" "}
                    <span className="caption muted">{role.name_en}</span>
                  </td>
                  <td>
                    <span className="num">{role.code}</span>
                  </td>
                  <td>
                    <span className="num">{role.permissions.length}</span>
                    {role.all_branches && (
                      <span className="pill pill--info perm-tag">{t("perm.all_branches_tag")}</span>
                    )}
                    {role.is_system && (
                      <span className="pill pill--neutral perm-tag">{t("perm.system_role")}</span>
                    )}
                  </td>
                  <td>
                    <span className="num">{role.users_count}</span>
                  </td>
                  <td>
                    <button
                      className="btn btn--secondary btn--sm"
                      type="button"
                      onClick={() => {
                        setEditingStaff(null);
                        setEditingRole(role.id);
                      }}
                    >
                      {role.code === "owner" ? t("perm.view") : t("perm.edit")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card perm-card">
        <div className="card__head">
          <div>
            <div className="card__title">{t("perm.staff")}</div>
            <div className="card__sub">{t("perm.staff_hint")}</div>
          </div>
          <div className="spacer" />
          <button
            className="btn btn--glass btn--sm"
            type="button"
            onClick={() => {
              setEditingRole(null);
              setEditingStaff(null);
              setAddingStaff(true);
            }}
          >
            {t("perm.add_staff")}
          </button>
        </div>
        {staff.isPending ? (
          <Loading rows={4} />
        ) : staff.isError ? (
          <LoadError onRetry={() => void staff.refetch()} />
        ) : staffRows.length === 0 ? (
          <div className="card__body muted">{t("perm.empty_staff")}</div>
        ) : (
          <table className="lines perm-table">
            <thead>
              <tr>
                <th>{t("perm.employee")}</th>
                <th>{t("perm.role")}</th>
                <th>{t("perm.branches")}</th>
                <th>{t("perm.grade")}</th>
                <th>{t("perm.overrides")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {staffRows.map((row) => (
                <tr key={row.id} aria-selected={editingStaff === row.id}>
                  <td>
                    <b>{row.full_name}</b>{" "}
                    <span className="caption muted num">{row.employee_id}</span>
                    {row.must_change_password && (
                      <span className="pill pill--warn perm-tag">{t("perm.must_change_tag")}</span>
                    )}
                  </td>
                  <td>{row.role.name_ar}</td>
                  <td>
                    {roleRows.find((r) => r.id === row.role.id)?.all_branches ? (
                      // A role that sees every branch has no branch rows: say so, or the owner
                      // reads "no branches" about the person who sees all of them.
                      <span>{t("perm.all_branches_short")}</span>
                    ) : row.branches.length === 0 ? (
                      <span className="muted">{t("perm.no_branches")}</span>
                    ) : (
                      <span className="num">{row.branches.map((b) => b.code).join(" · ")}</span>
                    )}
                  </td>
                  <td>
                    {row.grade ? <span className="num">{row.grade_name || row.grade}</span> : <span className="muted">—</span>}
                  </td>
                  <td>
                    <span className="num">{row.overrides.length}</span>
                  </td>
                  <td>
                    <button
                      className="btn btn--secondary btn--sm"
                      type="button"
                      onClick={() => {
                        setEditingRole(null);
                        setEditingStaff(row.id);
                      }}
                    >
                      {t("perm.edit")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {editingRole !== null && (
        <Panel
          title={
            editingRole === "new"
              ? t("perm.add_role")
              : roleBeingEdited?.code === "owner"
                ? t("perm.view_role")
                : t("perm.edit_role")
          }
          onClose={closePanels}
        >
          <RoleForm
            key={String(editingRole)}
            role={roleBeingEdited}
            modules={modules}
            onDone={closePanels}
            onCancel={closePanels}
          />
        </Panel>
      )}

      {staffBeingEdited && (
        <Panel title={t("perm.edit_staff")} onClose={closePanels}>
          <StaffEditor
            key={staffBeingEdited.id}
            staff={staffBeingEdited}
            roles={roleRows}
            branches={branchRows}
            modules={modules}
            grades={gradeRows}
            onDone={closePanels}
            onCancel={closePanels}
          />
        </Panel>
      )}

      {addingStaff && (
        <Panel title={t("perm.add_staff")} onClose={closePanels}>
          <NewStaffForm
            roles={roleRows}
            branches={branchRows}
            grades={gradeRows}
            onDone={closePanels}
            onCancel={closePanels}
          />
        </Panel>
      )}
    </>
  );
}
