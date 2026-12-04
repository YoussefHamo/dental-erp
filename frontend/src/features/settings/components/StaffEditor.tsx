import { useState } from "react";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useSaveOverrides, useSaveStaff } from "../hooks";
import { MONEY_PERMISSIONS } from "../types";
import type { BranchRow, CatalogueModule, Override, OverrideEffect, RoleRow, StaffRow } from "../types";

interface Props {
  staff: StaffRow;
  roles: RoleRow[];
  branches: BranchRow[];
  modules: CatalogueModule[];
  onDone: () => void;
  onCancel: () => void;
}

function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    const known: Record<string, string> = {
      own_role: "perm.err.own_role",
      owner_role: "perm.err.owner_role",
      owner_staff: "perm.err.owner_staff",
      inactive_staff: "perm.err.inactive_staff",
      inactive_branch: "perm.err.inactive_branch",
      all_branches_role: "perm.err.all_branches_role",
      unknown_role: "perm.err.unknown_role",
      unknown_branch: "perm.err.unknown_branch",
      owner_permissions: "perm.err.owner_permissions",
      roles_manage_owner_only: "perm.err.owner_locked",
      unknown_permission: "perm.err.unknown_permission",
    };
    const key = known[err.code];
    if (key) return t(key as Parameters<typeof t>[0]);
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("perm.err.generic");
}

const sameSet = (a: number[], b: number[]) =>
  a.length === b.length && [...a].sort().every((v, i) => v === [...b].sort()[i]);

/** One person: their role, the branches they work in, and their own grants and denies. */
export function StaffEditor({ staff, roles, branches, modules, onDone, onCancel }: Props) {
  const saveStaff = useSaveStaff(staff.id);
  const saveOverrides = useSaveOverrides(staff.id);
  const [roleId, setRoleId] = useState(staff.role.id);
  const [branchIds, setBranchIds] = useState(staff.branches.map((b) => b.id));
  const [overrides, setOverrides] = useState<Record<string, OverrideEffect | "">>(() =>
    Object.fromEntries(staff.overrides.map((o) => [o.codename, o.effect])),
  );
  const [clearedByRole, setClearedByRole] = useState(false);
  const [msg, setMsg] = useState("");

  const role = roles.find((r) => r.id === roleId);
  const roleSeesEveryBranch = role?.all_branches ?? false;
  const grants = modules
    .flatMap((m) => m.permissions)
    .filter((p) => overrides[p.codename] === "grant" && MONEY_PERMISSIONS.has(p.codename));

  const setOverride = (codename: string, value: OverrideEffect | "") =>
    setOverrides((now) => ({ ...now, [codename]: value }));

  // An override is a difference from the role. Move the person to another role and the old
  // differences no longer mean anything, so they go rather than being saved against a new base.
  const chooseRole = (next: number) => {
    if (next === roleId) return;
    setRoleId(next);
    if (next === staff.role.id) {
      setOverrides(Object.fromEntries(staff.overrides.map((o) => [o.codename, o.effect])));
      setClearedByRole(false);
    } else {
      setOverrides({});
      setClearedByRole(true);
    }
  };

  const selectableRoles = roles.filter((r) => r.code !== "owner" || r.id === staff.role.id);

  const toggleBranch = (id: number) =>
    setBranchIds((now) => (now.includes(id) ? now.filter((b) => b !== id) : [...now, id]));

  const submit = async () => {
    setMsg("");
    const roleChanged = roleId !== staff.role.id;
    const branchesChanged = !sameSet(branchIds, staff.branches.map((b) => b.id));
    const nextOverrides: Override[] = Object.entries(overrides)
      .filter((entry): entry is [string, OverrideEffect] => entry[1] === "grant" || entry[1] === "deny")
      .map(([codename, effect]) => ({ codename, effect }));
    const overridesChanged =
      nextOverrides.length !== staff.overrides.length ||
      nextOverrides.some(
        (o) => !staff.overrides.some((s) => s.codename === o.codename && s.effect === o.effect),
      );
    try {
      if (roleChanged || branchesChanged) {
        await saveStaff.mutateAsync({
          ...(roleChanged ? { role: roleId } : {}),
          ...(!roleSeesEveryBranch && branchesChanged ? { branches: branchIds } : {}),
        });
      }
      if (overridesChanged) await saveOverrides.mutateAsync({ overrides: nextOverrides });
      onDone();
    } catch (err) {
      setMsg(errorText(err));
    }
  };

  const pending = saveStaff.isPending || saveOverrides.isPending;

  return (
    <form
      className="perm-form"
      onSubmit={(ev) => {
        ev.preventDefault();
        void submit();
      }}
      noValidate
    >
      <div className="pt-form__grid">
        <div className="field">
          <label className="field__label" htmlFor={`staff-role-${staff.id}`}>
            {t("perm.role")}
          </label>
          <select
            className="input"
            id={`staff-role-${staff.id}`}
            value={roleId}
            onChange={(e) => chooseRole(Number(e.target.value))}
          >
            {selectableRoles.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name_ar}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="field">
        <span className="field__label">{t("perm.branches")}</span>
        {roleSeesEveryBranch ? (
          <p className="perm-warn">{t("perm.all_branches_staff_warning")}</p>
        ) : (
          <div className="perm-branches">
            {branches
              .filter((b) => b.is_active || branchIds.includes(b.id))
              .map((b) => (
                <label className="check" key={b.id}>
                  <input
                    type="checkbox"
                    checked={branchIds.includes(b.id)}
                    disabled={!b.is_active}
                    onChange={() => toggleBranch(b.id)}
                  />
                  <span>{b.name_ar}</span>
                  {!b.is_active && <span className="pill pill--neutral">{t("perm.branch_closed")}</span>}
                </label>
              ))}
          </div>
        )}
      </div>

      <div className="field">
        <span className="field__label">{t("perm.overrides")}</span>
        <span className="field__hint">{t("perm.overrides_hint")}</span>
        {clearedByRole && (
          <p className="perm-note" role="status">
            {t("perm.overrides_cleared")}
          </p>
        )}
        <div className="perm-grid">
          {modules.map((m) => (
            <fieldset className="perm-mod" key={m.module_en}>
              <legend className="perm-mod__title">{m.module_ar}</legend>
              {m.permissions.map((p) => (
                <div className="perm-ov" key={p.codename}>
                  <label className="perm-ov__label" htmlFor={`ov-${staff.id}-${p.codename}`}>
                    {p.name_ar}
                    {MONEY_PERMISSIONS.has(p.codename) && (
                      <span className="pill pill--warn perm-tag">{t("perm.money_tag")}</span>
                    )}
                  </label>
                  <select
                    className="input perm-ov__select"
                    id={`ov-${staff.id}-${p.codename}`}
                    value={overrides[p.codename] ?? ""}
                    onChange={(e) => setOverride(p.codename, e.target.value as OverrideEffect | "")}
                  >
                    <option value="">{t("perm.override_inherit")}</option>
                    <option value="grant">{t("perm.override_grant")}</option>
                    <option value="deny">{t("perm.override_deny")}</option>
                  </select>
                </div>
              ))}
            </fieldset>
          ))}
        </div>
        {grants.length > 0 && (
          <p className="perm-warn" role="status">
            <b>{t("perm.money_warning")}:</b> {grants.map((p) => p.name_ar).join("، ")}
          </p>
        )}
      </div>

      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button className="btn btn--glass" type="submit" disabled={pending}>
          {pending ? t("perm.saving") : t("perm.save")}
        </button>
        <button className="btn btn--ghost" type="button" onClick={onCancel}>
          {t("perm.cancel")}
        </button>
      </div>
    </form>
  );
}
