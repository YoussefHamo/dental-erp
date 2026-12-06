import { useQuery } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import * as api from "./api";
import type { Home } from "./types";

/** The day's picture, refreshed on the same minute as the calendar: a home left open while the
 *  clinic works should not go stale behind a receptionist who has not touched it. */
export function useHome(day: string, branch: number | null = null) {
  return useQuery<Home, ApiError>({
    queryKey: api.homeKey(day, branch),
    queryFn: () => api.fetchHome(day, branch),
    refetchInterval: 60_000,
  });
}
