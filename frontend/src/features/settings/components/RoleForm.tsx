import { useState } from "react";

import { t } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useDeleteRole, useSaveRole } from "../hooks";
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
    const known: Record<string, string> = {
      duplicate_role_code: "perm.err.duplicate_code",
      role_exists: "perm.err.duplicate_code",
      unknown_permission: "perm.err.unknown_permission",
      owner_role_locked: "perm.err.owner_locked",
      roles_manage_owner_only: "perm.err.owner_locked",
      system_role_fixed: "perm.delete_system",
      role_in_use: "perm.delete_in_use",
    };
    const key = known[err.code];
    if (key) return t(key as Parameters<typeof t>[0]);
    const first = Object.values(err.fieldErrors)[0];
    if (first && first.length > 0) return first.join("، ");
  }
  return t("perm.err.generic");
}

/** Create a role, edit one, or read the owner role, which is fixed. */
export function RoleForm({ role, modules, onDone, onCancel }: Props) {
  const save = useSaveRole(role?.id);
  const remove = useDeleteRole();
  const ownerLocked = role?.code === "owner";
  const [code, setCode] = useState(role?.code ?? "");
  const [nameAr, setNameAr] = useState(role?.name_ar ?? "");
  const [nameEn, setNameEn] = useState(role?.name_en ?? "");
  const [allBranches, setAllBranches] = useState(role?.all_branches ?? false);
  const [permissions, setPermissions] = useState<string[]>(
    ownerLocked ? modules.flatMap((m) => m.permissions.map((p) => p.codename)) : (role?.permissions ?? []),
  );
  const [confirmingDelete, setConfirmingDelete] = useState(false);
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

  const removeRole = () => {
    if (role === undefined) return;
    remove.mutate(role.id, { onSuccess: () => onDone(role), onError: (err) => setMsg(errorText(err)) });
  };

  if (ownerLocked) {
    return (
      <div className="perm-form">
        <p className="perm-note">{t("perm.owner_locked_note")}</p>
        <div className="pt-form__grid">
          <div className="field">
            <span className="field__label">{t("perm.role_name_ar")}</span>
            <span>{nameAr}</span>
          </div>
          <div className="field">
            <span className="field__label">{t("perm.role_name_en")}</span>
            <span dir="ltr">{nameEn}</span>
          </div>
        </div>
        <PermissionPicker
          modules={modules}
          selected={permissions}
          idPrefix="role-owner"
          disabled
        />
        <div className="pt-form__actions">
          <button className="btn btn--ghost" type="button" onClick={onCancel}>
            {t("perm.close")}
          </button>
        </div>
      </div>
    );
  }

  const canDelete = role !== undefined && !role.is_system && role.users_count === 0;
  const deleteReason = role?.is_system
    ? t("perm.delete_system")
    : role && role.users_count > 0
      ? t("perm.delete_in_use")
      : "";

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

      {role !== undefined && (
        <div className="perm-danger">
          {canDelete ? (
            confirmingDelete ? (
              <>
                <span className="caption">{t("perm.delete_confirm")}</span>
                <button
                  className="btn btn--danger btn--sm"
                  type="button"
                  disabled={remove.isPending}
                  onClick={removeRole}
                >
                  {remove.isPending ? t("perm.deleting") : t("perm.delete_yes")}
                </button>
                <button
                  className="btn btn--ghost btn--sm"
                  type="button"
                  onClick={() => setConfirmingDelete(false)}
                >
                  {t("perm.cancel")}
                </button>
              </>
            ) : (
              <button
                className="btn btn--danger btn--sm"
                type="button"
                onClick={() => setConfirmingDelete(true)}
              >
                {t("perm.delete_role")}
              </button>
            )
          ) : (
            <>
              <button className="btn btn--danger btn--sm" type="button" disabled>
                {t("perm.delete_role")}
              </button>
              <span className="caption muted">{deleteReason}</span>
            </>
          )}
        </div>
      )}
    </form>
  );
}
