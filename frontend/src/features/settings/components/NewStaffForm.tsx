import { useState } from "react";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useCreateStaff } from "../hooks";
import type { BranchRow, RoleOption, StaffCreateBody } from "../types";

interface Props {
  roles: RoleOption[];
  branches: BranchRow[];
  grades: { code: string; name_ar: string }[];
  onDone: () => void;
  onCancel: () => void;
}

/** A new person. The password typed here is temporary: the server makes them replace it. */
export function NewStaffForm({ roles, branches, grades, onDone, onCancel }: Props) {
  const create = useCreateStaff();
  const [employeeId, setEmployeeId] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  // No default: a form that starts on a role is how a careless save makes an accountant.
  const [roleId, setRoleId] = useState(0);
  const [branchIds, setBranchIds] = useState<number[]>([]);
  const [grade, setGrade] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState("");

  const role = roles.find((r) => r.id === roleId);
  const roleSeesEveryBranch = role?.all_branches ?? false;

  const submit = async () => {
    setMsg("");
    if (!roleId) {
      setMsg(t("perm.pick_role_error"));
      return;
    }
    const body: StaffCreateBody = {
      employee_id: employeeId.trim(),
      full_name: fullName.trim(),
      role_id: roleId,
      branch_ids: roleSeesEveryBranch ? [] : branchIds,
      password,
    };
    if (email.trim()) body.email = email.trim();
    if (grade) body.grade = grade;
    try {
      await create.mutateAsync(body);
      onDone();
    } catch (err) {
      if (err instanceof ApiError) {
        const first = Object.values(err.fieldErrors)[0];
        if (first && first.length > 0) {
          setMsg(first.join("، "));
          return;
        }
        if (err.message) {
          setMsg(err.message);
          return;
        }
      }
      setMsg(t("perm.err.generic"));
    }
  };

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
          <label className="field__label" htmlFor="new-staff-id">
            {t("perm.employee_id")}
          </label>
          <input
            className="input"
            id="new-staff-id"
            value={employeeId}
            onChange={(e) => setEmployeeId(e.target.value)}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="new-staff-name">
            {t("perm.full_name")}
          </label>
          <input
            className="input"
            id="new-staff-name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="new-staff-email">
            {t("perm.email_optional")}
          </label>
          <input
            className="input"
            id="new-staff-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="new-staff-role">
            {t("perm.role")}
          </label>
          <div className="select-wrap">
            <select
              className="select"
              id="new-staff-role"
              value={roleId}
              onChange={(e) => setRoleId(Number(e.target.value))}
            >
              <option value={0}>{t("perm.pick_role")}</option>
              {roles.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name_ar}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="field">
          <label className="field__label" htmlFor="new-staff-grade">
            {t("perm.grade")}
          </label>
          <div className="select-wrap">
            <select
              className="select"
              id="new-staff-grade"
              value={grade}
              onChange={(e) => setGrade(e.target.value)}
            >
              <option value="">{t("perm.no_grade")}</option>
              {grades.map((g) => (
                <option key={g.code} value={g.code}>
                  {g.name_ar}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      <div className="field">
        <span className="field__label">{t("perm.branches")}</span>
        {roleSeesEveryBranch ? (
          <p className="perm-warn">{t("perm.all_branches_staff_warning")}</p>
        ) : (
          <div className="perm-branches">
            {branches
              .filter((b) => b.is_active)
              .map((b) => (
                <label className="check" key={b.id}>
                  <input
                    type="checkbox"
                    checked={branchIds.includes(b.id)}
                    onChange={() =>
                      setBranchIds((now) =>
                        now.includes(b.id) ? now.filter((x) => x !== b.id) : [...now, b.id],
                      )
                    }
                  />
                  <span>{b.name_ar}</span>
                </label>
              ))}
          </div>
        )}
      </div>

      <div className="field">
        <label className="field__label" htmlFor="new-staff-password">
          {t("perm.temp_password")}
        </label>
        <input
          className="input"
          id="new-staff-password"
          type="text"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <span className="field__hint">{t("perm.temp_password_hint")}</span>
      </div>

      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button className="btn btn--glass" type="submit" disabled={create.isPending}>
          {create.isPending ? t("perm.saving") : t("perm.add_staff")}
        </button>
        <button className="btn btn--ghost" type="button" onClick={onCancel}>
          {t("perm.cancel")}
        </button>
      </div>
    </form>
  );
}
