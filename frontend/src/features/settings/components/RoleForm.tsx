import { useState } from "react";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useSaveRole } from "../hooks";
import type { CatalogueModule, RoleRow } from "../types";
import { PermissionPicker } from "./PermissionPicker";

interface Props {
  role?: RoleRow;
  modules: CatalogueModule[];
  onDone: (role: RoleRow) => void;
  onCancel: () => void;
}

function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === "duplicate_role_code" || err.code === "role_exists") return t("perm.err.duplicate_code");
    if (err.code === "unknown_permission") return t("perm.err.unknown_permission");
    if (err.code === "owner_role_locked" || err.code === "roles_manage_owner_only") return t("perm.err.owner_locked");
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("perm.err.generic");
}

/** Create a role, or edit one: names, the branch scope and the permission set. */
export function RoleForm({ role, modules, onDone, onCancel }: Props) {
  const save = useSaveRole(role?.id);
  const [code, setCode] = useState(role?.code ?? "");
  const [nameAr, setNameAr] = useState(role?.name_ar ?? "");
  const [nameEn, setNameEn] = useState(role?.name_en ?? "");
  const [allBranches, setAllBranches] = useState(role?.all_branches ?? false);
  const [permissions, setPermissions] = useState<string[]>(role?.permissions ?? []);
  const [msg, setMsg] = useState("");

  const toggle = (codename: string) =>
    setPermissions((now) =>
      now.includes(codename) ? now.filter((c) => c !== codename) : [...now, codename],
    );

  const submit = () => {
    if (!nameAr.trim() || !nameEn.trim()) return setMsg(t("perm.err.names_required"));
    if (role === undefined && !code.trim()) return setMsg(t("perm.err.code_required"));
    setMsg("");
    save.mutate(
      {
        ...(role === undefined ? { code } : {}),
        name_ar: nameAr,
        name_en: nameEn,
        permissions,
        all_branches: allBranches,
      },
      { onSuccess: onDone, onError: (err) => setMsg(errorText(err)) },
    );
  };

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
        {role === undefined && (
          <div className="field">
            <label className="field__label" htmlFor="role-code">
              {t("perm.role_code")}
              <span className="req" aria-hidden="true">*</span>
            </label>
            <input
              className="input input--num"
              id="role-code"
              value={code}
              maxLength={32}
              autoComplete="off"
              onChange={(e) => setCode(e.target.value)}
            />
            <span className="field__hint">{t("perm.role_code_hint")}</span>
          </div>
        )}
        <div className="field">
          <label className="field__label" htmlFor="role-name-ar">
            {t("perm.role_name_ar")}
            <span className="req" aria-hidden="true">*</span>
          </label>
          <input
            className="input"
            id="role-name-ar"
            value={nameAr}
            onChange={(e) => setNameAr(e.target.value)}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="role-name-en">
            {t("perm.role_name_en")}
          </label>
          <input
            className="input"
            id="role-name-en"
            dir="ltr"
            value={nameEn}
            onChange={(e) => setNameEn(e.target.value)}
          />
        </div>
        <div className="field">
          <label className="check">
            <input
              type="checkbox"
              checked={allBranches}
              onChange={(e) => setAllBranches(e.target.checked)}
            />
            <span>{t("perm.all_branches")}</span>
          </label>
          {allBranches && <span className="perm-warn">{t("perm.all_branches_warning")}</span>}
        </div>
      </div>

      <PermissionPicker
        modules={modules}
        selected={permissions}
        onToggle={toggle}
        idPrefix={`role-${role?.id ?? "new"}`}
      />

      {msg && (
        <p className="field__error" role="alert">
          {msg}
        </p>
      )}
      <div className="pt-form__actions">
        <button className="btn btn--glass" type="submit" disabled={save.isPending}>
          {save.isPending ? t("perm.saving") : t("perm.save")}
        </button>
        <button className="btn btn--ghost" type="button" onClick={onCancel}>
          {t("perm.cancel")}
        </button>
      </div>
    </form>
  );
}
