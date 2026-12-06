import { useEffect, useRef, type ReactNode } from "react";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";

const FOCUSABLE = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function Dialog({ title, onClose, children, footer, dismissible = true, closeButton = dismissible }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; dismissible?: boolean; closeButton?: boolean }) {
  const boxRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!dismissible) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, dismissible]);
  // A modal owns the keyboard: Tab stays inside it, and focus starts inside it. Without this, Tab
  // walked out into the page behind the scrim (found while auditing error visibility, 6 Dec).
  useEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const first = () => box.querySelector<HTMLElement>(FOCUSABLE);
    if (!box.contains(document.activeElement)) first()?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Tab") return;
      const items = Array.from(box.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (items.length === 0) return;
      const start = items[0];
      const end = items[items.length - 1];
      if (!start || !end) return;
      const active = document.activeElement as HTMLElement | null;
      if (!e.shiftKey && (active === end || !box.contains(active))) {
        e.preventDefault();
        start.focus();
      } else if (e.shiftKey && (active === start || !box.contains(active))) {
        e.preventDefault();
        end.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return (
    <div
      className="dlg-back"
      role="presentation"
      onMouseDown={(e) => dismissible && e.target === e.currentTarget && onClose()}
    >
      <div className="dlg" role="dialog" aria-modal="true" aria-label={title} ref={boxRef}>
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
