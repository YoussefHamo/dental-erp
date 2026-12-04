import { addDays, cairoDay, cairoIso, cairoMinutes, DURATIONS, fitsHours, hhmm, isLate, resizeDuration, slotAt, snapStart } from "../features/appointments/time";

describe("clinic time (Africa/Cairo, whatever the browser zone is)", () => {
  it("reads minutes and day in Cairo from an instant", () => {
    expect(cairoMinutes("2026-12-07T10:00:00+02:00")).toBe(600);
    expect(cairoMinutes("2026-12-07T08:00:00Z")).toBe(600);
    expect(cairoDay("2026-12-06T23:30:00Z")).toBe("2026-12-07");
  });
  it("builds the instant for a Cairo wall-clock time, in winter and in summer time", () => {
    expect(cairoIso("2026-12-07", 600)).toBe("2026-12-07T08:00:00.000Z");
    expect(cairoIso("2026-07-15", 600)).toBe("2026-07-15T07:00:00.000Z"); // DST: UTC+3
    expect(cairoMinutes(cairoIso("2026-07-15", 13 * 60 + 45))).toBe(13 * 60 + 45);
  });
  it("steps days and formats", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(hhmm(9 * 60 + 5)).toBe("09:05");
  });
});

describe("grid snapping (56 rows of 15 minutes, 09:00 to 23:00, column 1120px)", () => {
  it("snaps a drop to the nearest quarter hour", () => {
    expect(snapStart(0, 1120, 30)).toBe(9 * 60);
    expect(snapStart(160, 1120, 30)).toBe(11 * 60);
    expect(snapStart(169, 1120, 30)).toBe(11 * 60);
    expect(snapStart(171, 1120, 30)).toBe(11 * 60 + 15);
  });
  it("keeps the whole visit inside opening hours", () => {
    expect(snapStart(5000, 1120, 60)).toBe(22 * 60);
    expect(snapStart(-300, 1120, 60)).toBe(9 * 60);
  });
  it("picks the slot under the pointer for an empty-slot click", () => {
    expect(slotAt(169, 1120)).toBe(11 * 60);
    expect(slotAt(1119, 1120)).toBe(22 * 60 + 45);
  });
  it("resizes only to the allowed durations", () => {
    expect(DURATIONS).toEqual([15, 30, 45, 60, 90, 120]);
    expect(resizeDuration(160, 1120, 10 * 60)).toBe(60); // bottom edge at 11:00
    expect(resizeDuration(200, 1120, 10 * 60)).toBe(90); // 11:30
    expect(resizeDuration(5, 1120, 10 * 60)).toBe(15);
    expect(resizeDuration(5000, 1120, 22 * 60)).toBe(60); // cannot run past 23:00
  });
});

describe("late is derived from the clock, never a status", () => {
  const now = new Date("2026-12-07T08:20:00Z");
  it("flags booked and confirmed visits whose time has passed", () => {
    expect(isLate("booked", "2026-12-07T08:00:00Z", now)).toBe(true);
    expect(isLate("confirmed", "2026-12-07T08:20:00Z", now)).toBe(true);
    expect(isLate("booked", "2026-12-07T08:30:00Z", now)).toBe(false);
  });
  it("never flags a visit that has moved on", () => {
    for (const s of ["arrived", "progress", "done", "noshow", "cancelled", "postponed"]) {
      expect(isLate(s, "2026-12-07T08:00:00Z", now)).toBe(false);
    }
  });
});

describe("fitsHours", () => {
  const h = { start: "09:00", end: "17:00", break_start: "13:00", break_end: "14:00" };
  it("allows a slot inside the hours and clear of the break", () => {
    expect(fitsHours(h, 9 * 60, 9 * 60 + 30)).toBe(true);
    expect(fitsHours(h, 12 * 60 + 30, 13 * 60)).toBe(true);
    expect(fitsHours(h, 16 * 60 + 30, 17 * 60)).toBe(true);
  });
  it("refuses no hours, outside hours and the break", () => {
    expect(fitsHours(null, 600, 630)).toBe(false);
    expect(fitsHours(h, 16 * 60 + 45, 17 * 60 + 15)).toBe(false);
    expect(fitsHours(h, 8 * 60 + 45, 9 * 60 + 15)).toBe(false);
    expect(fitsHours(h, 12 * 60 + 45, 13 * 60 + 15)).toBe(false);
    expect(fitsHours(h, 13 * 60 + 30, 14 * 60)).toBe(false);
  });
});
