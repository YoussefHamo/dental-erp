import { describe, expect, it } from "vitest";

import {
  buildDaySlots,
  cairoSlotToIso,
  formatMinutes12h,
  shiftCairoDate,
  timeStringToMinutes,
  weekdayOfYmd,
} from "../lib/cairo";

describe("Cairo timezone and DST slot grid", () => {
  it("handles midnight 00:00 as end of day (1440) when close time", () => {
    expect(timeStringToMinutes("00:00", true)).toBe(1440);
    expect(timeStringToMinutes("00:00", false)).toBe(0);
    expect(timeStringToMinutes("09:30", false)).toBe(570);
  });

  it("shifts dates and matches Python weekday (0=Monday .. 6=Sunday)", () => {
    expect(shiftCairoDate("2026-12-23", 1)).toBe("2026-12-24");
    expect(shiftCairoDate("2026-12-23", -1)).toBe("2026-12-22");
    expect(weekdayOfYmd("2026-12-21")).toBe(0); // Monday
    expect(weekdayOfYmd("2026-12-26")).toBe(5); // Saturday
  });

  it("skips nonexistent spring-forward hour on 2026-04-24", () => {
    expect(cairoSlotToIso("2026-04-24", 0)).toBeNull();
    expect(cairoSlotToIso("2026-04-24", 60)).toBe("2026-04-23T22:00:00.000Z");
    const slots = buildDaySlots(0, 1440, "2026-04-24");
    expect(slots.length).toBe(92);
    expect(slots[0]?.minutes).toBe(60);
  });

  it("deduplicates fall-back repeated hour on 2026-10-29", () => {
    const slots = buildDaySlots(0, 1440, "2026-10-29");
    expect(slots.length).toBe(96);
    const isoSet = new Set(slots.map((s) => s.iso));
    expect(isoSet.size).toBe(96);
  });

  it("formats 12-hour Arabic labels", () => {
    expect(formatMinutes12h(0)).toBe("12:00 ص");
    expect(formatMinutes12h(570)).toBe("9:30 ص");
    expect(formatMinutes12h(720)).toBe("12:00 م");
    expect(formatMinutes12h(900)).toBe("3:00 م");
  });
});
