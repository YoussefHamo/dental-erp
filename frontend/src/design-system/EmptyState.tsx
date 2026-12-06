import type { ReactNode } from "react";

/** The empty state of a list. Renders nothing when the load failed, which is the whole point:
 *  "nothing here" is a claim a screen may only make when it knows (Youssef, 6 Dec). */
export function EmptyState({ failed, children }: { failed: boolean; children: ReactNode }) {
  if (failed) return null;
  return <>{children}</>;
}
