import type { ReactNode } from "react";

import { useLoadFailure } from "./useLoadFailure";

/** The empty state of a list. Renders nothing when the load failed, which is the whole point:
 *  "nothing here" is a claim a screen may only make when it knows (Youssef, 6 Dec).
 *
 *  Pass the queries the claim depends on by `q`, not a `failed` flag: an empty row can rest on a
 *  load the screen does not draw - the shift that explains why the list is empty, for one - and a
 *  failed one of those makes the claim just as wrong (reviewer, 6 Dec). `failed` stays for a
 *  query the caller has already latched itself.
 */
export function EmptyState({
  failed = false,
  q,
  children,
}: {
  failed?: boolean;
  q?: { isError: boolean; isSuccess: boolean; error: unknown };
  children: ReactNode;
}) {
  const load = useLoadFailure(q);
  if (failed || load.failed) return null;
  return <>{children}</>;
}
