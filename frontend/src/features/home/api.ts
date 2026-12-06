import { http } from "../../lib/http";
import type { Home } from "./types";

/** The branch the shell is showing is part of the key: another branch's day is another answer,
 *  and a key without it serves the first branch's figures under the second branch's name. */
export const homeKey = (day: string, branch: number | null) => ["home", day, branch ?? "all"] as const;

export const fetchHome = (day: string, branch: number | null) =>
  http.get<Home>(`/home/?date=${day}${branch === null ? "" : `&branch=${branch}`}`);
