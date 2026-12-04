import { useEffect } from "react";

import { t } from "../../../i18n";

interface Props {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}

/** A side panel that opens next to its table, so the row being edited stays in view. */
export function Panel({ title, onClose, children }: Props) {
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <section className="perm-panel" role="dialog" aria-label={title}>
      <header className="perm-panel__head">
        <h2 className="card__title">{title}</h2>
        <button className="icon-btn" type="button" onClick={onClose} aria-label={t("perm.close")}>
          ✕
        </button>
      </header>
      <div className="perm-panel__body">{children}</div>
    </section>
  );
}
