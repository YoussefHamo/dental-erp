import { useState } from "react";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useResetStaffPassword, useSaveOverrides, useSaveStaff } from "../hooks";
import { MONEY_PERMISSIONS } from "../types";
import { describeStaffChange, nextOverrides } from "../summary";
import type { BranchRow, CatalogueModule, OverrideEffect, RoleOption, StaffRow } from "../types";

interface Props {
  staff: StaffRow;
  roles: RoleOption[];
  branches: BranchRow[];
  modules: CatalogueModule[];
  grades: { code: string; name_ar: string }[];
  /** The role and the overrides are roles.manage: a staff.manage person sees them, cannot set them. */
  canManageRoles: boolean;
  canResetPassword: boolean;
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
      unknown_grade: "perm.err.unknown_grade",
      owner_permissions: "perm.err.owner_permissions",
      roles_manage_owner_only: "perm.err.owner_locked",
      unknown_permission: "perm.err.unknown_permission",
      open_shift_blocks_role: "perm.err.open_shift_blocks_role",
      open_shift_in_branch: "perm.err.open_shift_in_branch",
      future_appointments_in_branch: "perm.err.future_appointments_in_branch",
      sole_clinic_doctor_in_branch: "perm.err.sole_clinic_doctor",
      own_password: "perm.err.own_password",
      owner_password: "perm.err.owner_password",
      weak_password: "perm.err.weak_password",
      inactive_staff_password: "perm.err.inactive_staff",
    };
    const key = known[err.code];
    // A refusal from the server is shown as the server worded it: it names the person, the
    // branch and the thing to do first, and rewriting it here would lose that.
    if (err.code in known === false && err.message) return err.message;
    if (key) return t(key as Parameters<typeof t>[0]);
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
    if (err.message) return err.message;
  }
  return t("perm.err.generic");
}

const sameSet = (a: number[], b: number[]) =>
  a.length === b.length && [...a].sort().every((v, i) => v === [...b].sort()[i]);

/** One person: role, branches, grade, their own grants and denies, and a temporary password. */
export function StaffEditor({
  staff,
  roles,
  branches,
  modules,
  grades,
  canManageRoles,
  canResetPassword,
  onDone,
  onCancel,
}: Props) {
  const saveStaff = useSaveStaff(staff.id);
  const saveOverrides = useSaveOverrides(staff.id);
  const resetPassword = useResetStaffPassword(staff.id);
  const [roleId, setRoleId] = useState(staff.role.id);
  const [branchIds, setBranchIds] = useState(staff.branches.map((b) => b.id));
  const [grade, setGrade] = useState(staff.grade ?? "");
  const [overrides, setOverrides] = useState<Record<string, OverrideEffect | "">>(() =>
    Object.fromEntries(staff.overrides.map((o) => [o.codename, o.effect])),
  );
  const [clearedByRole, setClearedByRole] = useState(false);
  const [msg, setMsg] = useState("");
  const [review, setReview] = useState<string[] | null>(null);
  const [tempPassword, setTempPassword] = useState("");
  const [resetMsg, setResetMsg] = useState("");

  const role = roles.find((r) => r.id === roleId);
  const roleSeesEveryBranch = role?.all_branches ?? false;
  const grants = modules
    .flatMap((m) => m.permissions)
    .filter((p) => overrides[p.codename] === "grant" && MONEY_PERMISSIONS.has(p.codename));

  const setOverride = (codename: string, value: OverrideEffect | "") =>
    setOverrides((now) => ({ ...now, [codename]: value }));

  const chooseRole = (next: number) => {
    if (next === roleId) return;
    setRoleId(next);
    setReview(null);
    if (next === staff.role.id) {
      setOverrides(Object.fromEntries(staff.overrides.map((o) => [o.codename, o.effect])));
      setClearedByRole(false);
    } else {
      setOverrides({});
      setClearedByRole(true);
    }
  };

  const selectableRoles = roles.filter((r) => r.code !== "owner" || r.id === staff.role.id);

  const toggleBranch = (id: number) => {
    setReview(null);
    setBranchIds((now) => (now.includes(id) ? now.filter((b) => b !== id) : [...now, id]));
  };

  const save = async () => {
    setMsg("");
    const roleChanged = roleId !== staff.role.id;
    const branchesChanged = !sameSet(branchIds, staff.branches.map((b) => b.id));
    const gradeChanged = grade !== (staff.grade ?? "");
    const wanted = nextOverrides(overrides);
    const overridesChanged =
      wanted.length !== staff.overrides.length ||
      wanted.some((o) => !staff.overrides.some((s) => s.codename === o.codename && s.effect === o.effect));
    try {
      if (roleChanged || branchesChanged || gradeChanged) {
        await saveStaff.mutateAsync({
          ...(roleChanged ? { role: roleId } : {}),
          ...(!roleSeesEveryBranch && branchesChanged ? { branches: branchIds } : {}),
          ...(gradeChanged ? { grade } : {}),
        });
      }
      if (overridesChanged) await saveOverrides.mutateAsync({ overrides: wanted });
      onDone();
    } catch (err) {
      setReview(null);
      setMsg(errorText(err));
    }
  };

  const submit = () => {
    const lines = describeStaffChange({
      staff,
      roles,
      branches,
      modules,
      roleId,
      branchIds: roleSeesEveryBranch ? staff.branches.map((b) => b.id) : branchIds,
      overrides,
      grade,
      grades,
    });
    if (lines.length === 0) {
      setMsg(t("perm.nothing_changed"));
      return;
    }
    setReview(lines);
  };

  const pending = saveStaff.isPending || saveOverrides.isPending;

  const resetThePassword = async () => {
    setResetMsg("");
    try {
      await resetPassword.mutateAsync(tempPassword);
      setTempPassword("");
      setResetMsg(t("perm.password_reset_done"));
    } catch (err) {
      setResetMsg(errorText(err));
    }
  };

  if (review) {
    return (
      <div className="perm-form">
        <p className="field__label">{t("perm.confirm_title")}</p>
        <ul className="perm-review">
          {review.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        {msg && (
          <p className="field__error" role="alert">
            {msg}
          </p>
        )}
        <div className="pt-form__actions">
          <button className="btn btn--glass" type="button" disabled={pending} onClick={() => void save()}>
            {pending ? t("perm.saving") : t("perm.confirm_save")}
          </button>
          <button className="btn btn--ghost" type="button" onClick={() => setReview(null)}>
            {t("perm.back_to_edit")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <form
      className="perm-form"
      onSubmit={(ev) => {
        ev.preventDefault();
        submit();
      }}
      noValidate
    >
      <div className="pt-form__grid">
        <div className="field">
          <label className="field__label" htmlFor={`staff-role-${staff.id}`}>
            {t("perm.role")}
          </label>
          {canManageRoles ? (
            <div className="select-wrap">
              <select
                className="select"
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
          ) : (
            <>
              <p className="input" id={`staff-role-${staff.id}`}>
                {staff.role.name_ar}
              </p>
              <span className="field__hint">{t("perm.role_owner_only")}</span>
            </>
          )}
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`staff-grade-${staff.id}`}>
            {t("perm.grade")}
          </label>
          <div className="select-wrap">
            <select
              className="select"
              id={`staff-grade-${staff.id}`}
              value={grade}
              onChange={(e) => {
                setGrade(e.target.value);
                setReview(null);
              }}
            >
              <option value="">{t("perm.no_grade")}</option>
              {grades.map((g) => (
                <option key={g.code} value={g.code}>
                  {g.name_ar}
                </option>
              ))}
            </select>
          </div>
          <span className="field__hint">{t("perm.grade_hint")}</span>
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

      {canManageRoles && (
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
                    onChange={(e) => {
                      setOverride(p.codename, e.target.value as OverrideEffect | "");
                      setReview(null);
                    }}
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
      )}

      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button className="btn btn--glass" type="submit" disabled={pending}>
          {t("perm.review")}
        </button>
        <button className="btn btn--ghost" type="button" onClick={onCancel}>
          {t("perm.cancel")}
        </button>
      </div>

      {canResetPassword && (
      <div className="perm-reset">
        <span className="field__label">{t("perm.reset_password")}</span>
        <span className="field__hint">{t("perm.reset_password_hint")}</span>
        <div className="perm-reset__row">
          <input
            className="input"
            type="text"
            autoComplete="new-password"
            value={tempPassword}
            placeholder={t("perm.temp_password_placeholder")}
            onChange={(e) => setTempPassword(e.target.value)}
          />
          <button
            className="btn btn--secondary btn--sm"
            type="button"
            disabled={tempPassword.length < 8 || resetPassword.isPending}
            onClick={() => void resetThePassword()}
          >
            {resetPassword.isPending ? t("perm.saving") : t("perm.reset_password_action")}
          </button>
        </div>
        {resetMsg && (
          <p className={resetMsg === t("perm.password_reset_done") ? "perm-note" : "field__error"} role="status">
            {resetMsg}
          </p>
        )}
      </div>
      )}
    </form>
  );
}
