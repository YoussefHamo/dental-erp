import { describe, expect, it } from "vitest";

import { cairoDayStart, cairoInstant, cairoIso, cairoSpan } from "../lib/cairo";
import { clockText } from "../lib/clock";
import { daySlots, type DayWindow } from "../features/appointments/time";

// The three days that break naive wall-clock arithmetic in Africa/Cairo, 2026:
//   23 April  the last full day before summer time starts at 24:00 (00:00 becomes 01:00)
//   24 April  the day the clock jumps: 00:00 to 00:59 never happen, the day is 23 hours long
//   29 October the day summer time ends: 23:00 to 23:59 happen twice, the day is 25 hours long
const WHOLE: DayWindow = { open: 0, close: 1440 };
const ALL_DAY = { start: "00:00", end: "00:00", break_start: null, break_end: null };

const chips = (day: string, duration = 30) => daySlots(day, 10, { hours: ALL_DAY, busy: [] }, WHOLE, [], duration);

const iso = (ms: number) => new Date(ms).toISOString();
const next = (day: string) => new Date(Date.parse(`${day}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);

describe("the days the Cairo clock moves", () => {
  it("probes every day that the arithmetic can get wrong", () => {
    for (const day of ["2026-04-23", "2026-04-24", "2026-10-29"]) {
      const list = chips(day);
      const instants = list.map((s) => cairoInstant(day, s.start));
      console.log(
        [
          day,
          `day starts ${iso(cairoDayStart(day))}`,
          `day ends ${iso(cairoDayStart(next(day)))}`,
          `${list.length} chips`,
          `first ${clockText(list[0]?.start ?? 0)} -> ${iso(instants[0] ?? 0)}`,
          `last ${clockText(list[list.length - 1]?.start ?? 0)} -> ${iso(instants[instants.length - 1] ?? 0)}`,
          `23:00 -> ${iso(cairoInstant(day, 23 * 60) ?? 0)}`,
          `00:00 -> ${cairoInstant(day, 0) === null ? "does not exist" : iso(cairoInstant(day, 0) as number)}`,
          `00:45 -> ${cairoInstant(day, 45) === null ? "does not exist" : iso(cairoInstant(day, 45) as number)}`,
          `distinct instants ${new Set(instants).size}/${instants.length}`,
        ].join(" | "),
      );
    }
  });

  it("no two chips of a day ever resolve to the same instant", () => {
    for (const day of ["2026-04-23", "2026-04-24", "2026-10-29", "2026-10-30", "2026-12-05"]) {
      const list = chips(day);
      const instants = list.map((s) => cairoInstant(day, s.start));
      expect(instants.every((i) => i !== null)).toBe(true);
      expect(new Set(instants).size).toBe(instants.length);
    }
  });

  it("drops the four wall clocks 24 April never has and starts the day at 01:00", () => {
    const list = chips("2026-04-24");
    expect(list[0]?.start).toBe(60);
    expect(list.map((s) => s.start)).not.toContain(0);
    expect(list.map((s) => s.start)).not.toContain(15);
    expect(cairoInstant("2026-04-24", 0)).toBeNull();
    expect(cairoInstant("2026-04-24", 45)).toBeNull();
    // 01:00 local is the first instant of the local day: midnight itself never happens.
    expect(iso(cairoInstant("2026-04-24", 60) as number)).toBe("2026-04-23T22:00:00.000Z");
    expect(cairoDayStart("2026-04-24")).toBe(cairoInstant("2026-04-24", 60));
  });

  it("reads the last quarter of 23 April as the end of that day, not 01:00 the next morning", () => {
    const start = cairoIso("2026-04-23", 23 * 60 + 45);
    const end = cairoIso("2026-04-23", 24 * 60);
    expect(start).toBe("2026-04-23T21:45:00.000Z");
    expect(end).toBe("2026-04-23T22:00:00.000Z");
    expect(new Date(end).getTime() - new Date(start).getTime()).toBe(15 * 60_000);
    expect(new Date(end).getTime()).toBe(cairoDayStart("2026-04-24"));
  });

  it("gives a late visit on 29 October its real length, whatever it reaches", () => {
    // The chips that reach midnight start in the first pass (20:00Z to 20:45Z). Their end is the
    // start instant plus the length; reading it as the next day's first instant would send 75
    // minutes for a 15-minute chip, and 90 or 120 are legal lengths, so the server would take them.
    const cases: [number, number, string, string][] = [
      [23 * 60 + 45, 15, "2026-10-29T20:45:00.000Z", "2026-10-29T21:00:00.000Z"],
      [23 * 60 + 30, 30, "2026-10-29T20:30:00.000Z", "2026-10-29T21:00:00.000Z"],
      [23 * 60, 60, "2026-10-29T20:00:00.000Z", "2026-10-29T21:00:00.000Z"],
      [22 * 60, 120, "2026-10-29T19:00:00.000Z", "2026-10-29T21:00:00.000Z"],
    ];
    for (const [start, dur, wantStart, wantEnd] of cases) {
      const span = cairoSpan("2026-10-29", start, dur);
      expect(span.start).toBe(wantStart);
      expect(span.end).toBe(wantEnd);
      expect((Date.parse(span.end) - Date.parse(span.start)) / 60_000).toBe(dur);
    }
  });

  it("resolves the hour 29 October has twice to its first pass, once", () => {
    const list = chips("2026-10-29");
    const late = list.filter((s) => s.start >= 23 * 60);
    expect(late.map((s) => s.start)).toEqual([1380, 1395, 1410]);
    // 23:00 and 23:30 each happen twice that night; the chip is the first pass, the one at +03.
    expect(iso(cairoInstant("2026-10-29", 1380) as number)).toBe("2026-10-29T20:00:00.000Z");
    expect(iso(cairoInstant("2026-10-29", 1410) as number)).toBe("2026-10-29T20:30:00.000Z");
    expect(cairoDayStart("2026-10-30")).toBe(Date.parse("2026-10-29T22:00:00.000Z"));
  });
});
