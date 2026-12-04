import { ar, type MessageKey } from "./ar";

/** Single-locale lookup today (ar). English plugs in here without touching components. */
export function t(key: MessageKey): string {
  return ar[key];
}
export type { MessageKey };
