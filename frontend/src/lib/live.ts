/** The live signal: one cheap question per branch, asked on the same five-second beat by every
 * open screen. A screen keeps the stamps it got last and refetches only the part that moved.
 *
 * The poll stops while the tab is hidden and one check runs as soon as it is visible again, so
 * twenty-five people with fifteen tabs open cost one request a tab every five seconds and nothing
 * while they are away from the screen. The sixty-second poll on each screen stays as the net for a
 * signal that never arrives.
 */

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { ApiError, http } from "./http";

export const LIVE_INTERVAL_MS = 5_000;

export interface LiveStamps {
  appointments: string | null;
  chart: string | null;
  notifications: string | null;
}

/** A counter per thing: it goes up when that thing's stamp moves, and never before the baseline. */
export type LiveMoved = { appointments: number; chart: number; notifications: number };

const NONE: LiveMoved = { appointments: 0, chart: 0, notifications: 0 };

interface LiveBody extends LiveStamps {
  now: string;
  branch: number;
}

export function useLiveSignal(
  branch: number | null | undefined,
  patient?: number | null,
): LiveMoved {
  const [moved, setMoved] = useState<LiveMoved>(NONE);
  const seen = useRef<LiveStamps | null>(null);
  const query = useQuery<LiveBody, ApiError, LiveStamps>({
    queryKey: ["live", branch ?? 0, patient ?? 0],
    // With a patient the chart stamp is that file's, so an open chart never jumps for another
    // patient's work.
    queryFn: () =>
      http.get<LiveBody>(`/live/?branch=${branch}${patient ? `&patient=${patient}` : ""}`),
    enabled: branch != null,
    refetchInterval: LIVE_INTERVAL_MS,
    // A hidden tab asks nothing; coming back runs one check at once.
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    staleTime: 0,
    retry: false,
    select: (body) => ({
      appointments: body.appointments,
      chart: body.chart,
      notifications: body.notifications,
    }),
  });

  const stamps = query.data;
  useEffect(() => {
    if (!stamps) return;
    const before = seen.current;
    seen.current = stamps;
    if (!before) return; // the first answer is the baseline: nothing has moved yet
    setMoved((c) => ({
      appointments: c.appointments + (stamps.appointments === before.appointments ? 0 : 1),
      chart: c.chart + (stamps.chart === before.chart ? 0 : 1),
      notifications: c.notifications + (stamps.notifications === before.notifications ? 0 : 1),
    }));
  }, [stamps]);

  return moved;
}
