import { ar, type MessageKey } from "./ar";

export function t(key: MessageKey, params?: Record<string, string | number>): string {
  const template: string = ar[key];
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (_, name: string) => {
    const val = params[name];
    return val === undefined ? `{${name}}` : String(val);
  });
}

export function weekdayLabel(weekday: number): string {
  const keys: MessageKey[] = ["day0", "day1", "day2", "day3", "day4", "day5", "day6"];
  const key = keys[weekday];
  return key ? t(key) : "";
}
