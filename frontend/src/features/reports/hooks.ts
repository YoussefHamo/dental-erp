import { useQuery } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import * as api from "./api";
import type { Report } from "./types";

/** A period's report. Not refreshed on a timer: a report is a statement about a period that
 *  has already happened, and a number that changes under the reader is worse than a stale one. */
export function useReports(start: string, end: string, branch: number | null = null) {
  return useQuery<Report, ApiError>({
    queryKey: api.reportsKey(start, end, branch),
    queryFn: () => api.fetchReports(start, end, branch),
  });
}
