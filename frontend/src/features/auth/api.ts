import { apiFetch } from "../../lib/http";
import type { UserInfo } from "./types";

export const authKeys = {
  me: ["auth", "me"] as const,
};

export function fetchMe(): Promise<UserInfo> {
  return apiFetch<UserInfo>("/api/v1/auth/me/");
}

export function loginRequest(payload: { identifier: string; password: string }): Promise<UserInfo> {
  return apiFetch<UserInfo>("/api/v1/auth/login/", { method: "POST", body: payload });
}

export function logoutRequest(): Promise<{ status: string }> {
  return apiFetch<{ status: string }>("/api/v1/auth/logout/", { method: "POST" });
}
