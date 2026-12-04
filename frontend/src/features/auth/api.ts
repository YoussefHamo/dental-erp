import { http } from "../../lib/http";
import type { LoginValues } from "./schema";
import type { Me } from "./types";

export const authKeys = {
  me: () => ["auth", "me"] as const,
};

export const fetchCsrf = () => http.get<{ detail: string }>("/auth/csrf/");
export const fetchMe = () => http.get<Me>("/auth/me/");
export const postLogin = (values: LoginValues) => http.post<Me>("/auth/login/", values);
export const postLogout = () => http.post<void>("/auth/logout/");
