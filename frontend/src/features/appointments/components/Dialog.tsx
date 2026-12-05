import { useEffect, type ReactNode } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";

export function Dialog({ title, onClose, children, footer, dismissible = true, closeButton = dismissible }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; dismissible?: boolean; closeButton?: boolean }) {
  useEffect(() => {
    if (!dismissible) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, dismissible]);
  return (
    <div
      className="dlg-back"
      role="presentation"
      onMouseDown={(e) => dismissible && e.target === e.currentTarget && onClose()}
    >
      <div className="dlg" role="dialog" aria-modal="true" aria-label={title}>
        <div className="dlg__head">
          <h2 className="dlg__title">{title}</h2>
          {closeButton && (
            <button className="icon-btn icon-btn--sm" type="button" aria-label={t("common.close")} onClick={onClose}>
              <Icon name="x" />
            </button>
          )}
        </div>
        <div className="dlg__body">{children}</div>
        {footer && <div className="dlg__foot">{footer}</div>}
      </div>
    </div>
  );
}
