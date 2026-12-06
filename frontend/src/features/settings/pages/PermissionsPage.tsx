import { useState } from "react";
import { Navigate } from "react-router-dom";

import { t } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import {
  useBranches,
  useCatalogue,
  useGrades,
  useRoleOptions,
  useRoles,
  useStaff,
} from "../hooks";
import { Panel } from "../../../design-system/Panel";
import { RoleForm } from "../components/RoleForm";
import { StaffEditor } from "../components/StaffEditor";
import { NewStaffForm } from "../components/NewStaffForm";
import { peopleCount, permissionsCount, overridesCount } from "../../../lib/plural";
import type { RoleRow } from "../types";
import { LoadError } from "../../../design-system/LoadError";

function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="perm-skeleton" role="status" aria-label={t("common.loading")}>
      {Array.from({ length: rows }, (_, i) => (
        <div className="perm-skeleton__row" key={i} />
      ))}
    </div>
  );
}

function RolesLoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <div className="card__body" role="alert">
      <LoadError error={error} message={t("perm.load_error")} onRetry={onRetry} small />
    </div>
  );
}

/** Settings → Permissions.
 *
 *  Two powers share this screen and they are not the same one (spec 03-roles):
 *  roles.manage is the owner's - the roles themselves and anyone's own overrides; staff.manage is
 *  the owner's, a branch manager's and HR's - adding a person and setting their branch and grade.
 *  So the screen renders whichever half the person holds, and never the other. */
export function PermissionsPage() {
  const me = useMe();
  const perms = me.data?.permissions ?? [];
  const canManageRoles = perms.includes("roles.manage");
  const canManageStaff = perms.includes("staff.manage");
  const roles = useRoles(canManageRoles);
  const catalogue = useCatalogue(canManageRoles);
  const staff = useStaff(canManageStaff);
  const roleOptions = useRoleOptions(canManageStaff && !canManageRoles);
  const branches = useBranches(canManageStaff || canManageRoles);
  const grades = useGrades(canManageStaff);
  const [editingRole, setEditingRole] = useState<number | "new" | null>(null);
  const [editingStaff, setEditingStaff] = useState<number | null>(null);
  const [addingStaff, setAddingStaff] = useState(false);

  if (me.isPending) return <Loading rows={4} />;
  if (me.data && !canManageRoles && !canManageStaff) {
    return <Navigate to="/" replace />;
  }

  const modules = catalogue.data?.modules ?? [];
  const roleRows = roles.data ?? [];
  // The staff form only needs a name and a branch scope per role. With roles.manage it already
  // has them; without it, the picker endpoint supplies exactly that and no permission sets.
  const roleChoices = canManageRoles ? roleRows : (roleOptions.data ?? []);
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
        {canManageRoles && (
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
        )}
      </div>

      {canManageRoles && (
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
          <RolesLoadError error={roles.error} onRetry={() => void roles.refetch()} />
        ) : roleRows.length === 0 ? (
          <div className="card__body muted">{t("perm.empty_roles")}</div>
        ) : (
          <div className="lines-scroll">
            <table className="lines perm-table">
              <thead>
                <tr>
                  <th>{t("perm.role")}</th>
                  <th>{t("perm.role_permissions")}</th>
                  <th>{t("perm.users_count")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {roleRows.map((role: RoleRow) => (
                  <tr key={role.id} aria-selected={editingRole === role.id}>
                    <td>
                      <b>{role.name_ar}</b>
                    </td>
                    <td>
                      <span className="num">{permissionsCount(role.permissions.length)}</span>
                      {role.all_branches && (
                        <span className="pill pill--info perm-tag">{t("perm.all_branches_tag")}</span>
                      )}
                      {role.is_system && (
                        <span className="pill pill--neutral perm-tag">{t("perm.system_role")}</span>
                      )}
                    </td>
                    <td>
                      <span className="num">{peopleCount(role.users_count)}</span>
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
          </div>
        )}
      </div>
      )}

      {canManageStaff && (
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
          <RolesLoadError error={staff.error} onRetry={() => void staff.refetch()} />
        ) : staffRows.length === 0 ? (
          <div className="card__body muted">{t("perm.empty_staff")}</div>
        ) : (
          <div className="lines-scroll">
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
                      {roleChoices.find((r) => r.id === row.role.id)?.all_branches ? (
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
                      <span className="num">{overridesCount(row.overrides.length)}</span>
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
          </div>
        )}
      </div>
      )}

      {canManageRoles && editingRole !== null && (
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

      {canManageStaff && staffBeingEdited && (
        <Panel title={t("perm.edit_staff")} onClose={closePanels}>
          <StaffEditor
            key={staffBeingEdited.id}
            staff={staffBeingEdited}
            roles={roleChoices}
            branches={branchRows}
            modules={modules}
            grades={gradeRows}
            canManageRoles={canManageRoles}
            canResetPassword={canManageStaff}
            onDone={closePanels}
            onCancel={closePanels}
          />
        </Panel>
      )}

      {canManageStaff && addingStaff && (
        <Panel title={t("perm.add_staff")} onClose={closePanels}>
          <NewStaffForm
            roles={roleChoices}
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
