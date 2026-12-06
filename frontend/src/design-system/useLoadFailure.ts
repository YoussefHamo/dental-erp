import { useState } from "react";

/** The load failure a screen should draw, kept while the retry is in flight.
 *
 *  A refetch of a query that has no data yet flips it back to `pending` and clears `error`, so a
 *  screen that branches on `isPending` / `isError` takes its error surface off the page and puts it
 *  back on every poll - which is a blink for the eye and a second announcement for a screen reader,
 *  every sixty seconds, for as long as the server is down (audit, 6 Dec).
 *
 *  So the failure is latched: it stays until a load actually succeeds, and the last error stays with
 *  it so a refusal is still drawn as a refusal rather than as a retry-able failure.
 */
export function useLoadFailure(q?: { isError: boolean; isSuccess: boolean; error: unknown }): {
  failed: boolean;
  error: unknown;
} {
  const [held, setHeld] = useState<{ error: unknown } | null>(null);
  if (!q) return { failed: false, error: null };
  if (q.isSuccess) {
    if (held) setHeld(null);
  } else if (q.isError && (!held || held.error !== q.error)) {
    setHeld({ error: q.error });
  }
  const error = q.isError ? q.error : (held?.error ?? null);
  return { failed: error !== null, error };
}
