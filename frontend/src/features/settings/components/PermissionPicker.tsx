import { t } from "../../../i18n";
import { MONEY_PERMISSIONS } from "../types";
import type { CatalogueModule } from "../types";

interface Props {
  modules: CatalogueModule[];
  selected: string[];
  onToggle?: (codename: string) => void;
  idPrefix: string;
  disabled?: boolean;
}

/** The catalogue, grouped by module with Arabic labels, and a warning on anything money. */
export function PermissionPicker({ modules, selected, onToggle, idPrefix, disabled }: Props) {
  const money = modules
    .flatMap((m) => m.permissions)
    .filter((p) => selected.includes(p.codename) && MONEY_PERMISSIONS.has(p.codename));
  return (
    <div className="perm-grid">
      {modules.map((m) => (
        <fieldset className="perm-mod" key={m.module_en}>
          <legend className="perm-mod__title">{m.module_ar}</legend>
          {m.permissions.map((p) => (
            <label className="check perm-check" key={p.codename}>
              <input
                type="checkbox"
                id={`${idPrefix}-${p.codename}`}
                checked={selected.includes(p.codename)}
                disabled={disabled}
                onChange={() => onToggle?.(p.codename)}
              />
              <span>{p.name_ar}</span>
              {MONEY_PERMISSIONS.has(p.codename) && (
                <span className="pill pill--warn perm-tag" title={t("perm.money_hint")}>
                  {t("perm.money_tag")}
                </span>
              )}
            </label>
          ))}
        </fieldset>
      ))}
      {money.length > 0 && !disabled && (
        <p className="perm-warn" role="status">
          <b>{t("perm.money_warning")}:</b> {money.map((p) => p.name_ar).join("، ")}
        </p>
      )}
    </div>
  );
}
