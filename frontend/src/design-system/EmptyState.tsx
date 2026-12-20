import type { ReactNode } from "react";

export function EmptyState({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="card empty-box">
      <strong style={{ color: "var(--color-text)", fontSize: "15px" }}>{title}</strong>
      {hint ? <span className="muted">{hint}</span> : null}
      {action ? <div>{action}</div> : null}
    </div>
  );
}
