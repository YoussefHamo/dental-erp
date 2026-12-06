import { http } from "../../lib/http";
import type { Report } from "./types";

/** The branch the shell is showing, or null for the centre. A branch report and the centre report
 *  are different statements, so the branch is part of the key: switching must refetch. */
export const reportsKey = (start: string, end: string, branch: number | null) =>
  ["reports", start, end, branch ?? "all"] as const;

export const fetchReports = (start: string, end: string, branch: number | null) =>
  http.get<Report>(
    `/reports/?start=${start}&end=${end}${branch === null ? "" : `&branch=${branch}`}`,
  );
