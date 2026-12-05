import { http } from "../../lib/http";
import type { Home } from "./types";

export const homeKey = (day: string) => ["home", day] as const;

export const fetchHome = (day: string) => http.get<Home>(`/home/?date=${day}`);
