import { useEffect, useRef, useState } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { useBranch } from "../branchContext";

export function BranchSwitcher() {
  const { branches, current, select, allSelected, selectAll, allAvailable } = useBranch();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!current) {
    return <span className="caption muted">{t("branch.none")}</span>;
  }
  const canSeeAll = allAvailable && branches.length > 1;
  const single = branches.length === 1;

  return (
    <div className="branch-switch-wrap" ref={root}>
      <button
        className="branch-switch"
        type="button"
        aria-label={t("shell.branch_switch")}
        aria-haspopup="listbox"
        aria-expanded={open}
        disabled={single}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="branch-switch__icon">
          <Icon name="grid" />
        </span>
        <span>
          <span className="branch-switch__name">
            {t("shell.branch_label")} {allSelected ? t("home.scope.all") : current.name_ar}
          </span>
          <br />
          <span className="branch-switch__meta">{allSelected ? t("branch.all_code") : current.code}</span>
        </span>
        {!single && <Icon name="chevron-down" />}
      </button>
      {open && (
        <ul className="branch-menu" role="listbox" aria-label={t("shell.branch_switch")}>
          {canSeeAll && (
            <li role="option" aria-selected={allSelected}>
              <button
                type="button"
                className="branch-menu__item"
                onClick={() => {
                  selectAll();
                  setOpen(false);
                }}
              >
                <span>{t("home.scope.all")}</span>
                <span className="caption muted">{t("branch.all_code")}</span>
              </button>
            </li>
          )}
          {branches.map((b) => (
            <li key={b.id} role="option" aria-selected={!allSelected && b.id === current.id}>
              <button
                type="button"
                className="branch-menu__item"
                onClick={() => {
                  select(b.id);
                  setOpen(false);
                }}
              >
                <span>{b.name_ar}</span>
                <span className="caption muted">{b.code}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
