import { addDays, busyBands, cairoDay, cairoIso, cairoMinutes, daySlots, dayWindow, DURATIONS, endMinutes, fitsHours, hhmm, isLate, resizeDuration, slotAt, snapStart } from "../features/appointments/time";

// The old fixed 9-to-11 day, used here as one window among others: the grid takes whatever the
// branch trades that day.
const NINE_TO_ELEVEN = { open: 9 * 60, close: 23 * 60 };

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
    expect(snapStart(0, 1120, 30, NINE_TO_ELEVEN)).toBe(9 * 60);
    expect(snapStart(160, 1120, 30, NINE_TO_ELEVEN)).toBe(11 * 60);
    expect(snapStart(169, 1120, 30, NINE_TO_ELEVEN)).toBe(11 * 60);
    expect(snapStart(171, 1120, 30, NINE_TO_ELEVEN)).toBe(11 * 60 + 15);
  });
  it("keeps the whole visit inside opening hours", () => {
    expect(snapStart(5000, 1120, 60, NINE_TO_ELEVEN)).toBe(22 * 60);
    expect(snapStart(-300, 1120, 60, NINE_TO_ELEVEN)).toBe(9 * 60);
  });
  it("picks the slot under the pointer for an empty-slot click", () => {
    expect(slotAt(169, 1120, NINE_TO_ELEVEN)).toBe(11 * 60);
    expect(slotAt(1119, 1120, NINE_TO_ELEVEN)).toBe(22 * 60 + 45);
  });
  it("resizes only to the allowed durations", () => {
    expect(DURATIONS).toEqual([15, 30, 45, 60, 90, 120]);
    expect(resizeDuration(160, 1120, 10 * 60, DURATIONS, NINE_TO_ELEVEN)).toBe(60); // bottom edge at 11:00
    expect(resizeDuration(200, 1120, 10 * 60, DURATIONS, NINE_TO_ELEVEN)).toBe(90); // 11:30
    expect(resizeDuration(5, 1120, 10 * 60, DURATIONS, NINE_TO_ELEVEN)).toBe(15);
    expect(resizeDuration(5000, 1120, 22 * 60, DURATIONS, NINE_TO_ELEVEN)).toBe(60); // cannot run past 23:00
  });
});

describe("the day the branch actually trades (spec 05: the centre sets its own hours)", () => {
  it("reads a closing 00:00 as midnight at the end of the day", () => {
    expect(endMinutes("00:00")).toBe(24 * 60);
    expect(endMinutes("23:45")).toBe(23 * 60 + 45);
    expect(endMinutes("09:00")).toBe(9 * 60);
  });
  it("draws the branch's own hours, whatever they are", () => {
    expect(dayWindow({ open: "07:00", close: "00:00", is_default: false }, [])).toEqual({
      open: 7 * 60,
      close: 24 * 60,
    });
    expect(dayWindow({ open: "10:00", close: "18:00", is_default: false }, [])).toEqual({
      open: 10 * 60,
      close: 18 * 60,
    });
  });
  it("draws the hours someone works while the branch has not set its own week", () => {
    const doctors = [
      { hours: { start: "09:00", end: "17:00" } },
      { hours: { start: "10:00", end: "21:30" } },
      { hours: null },
    ];
    expect(dayWindow({ open: "00:00", close: "00:00", is_default: true }, doctors)).toEqual({
      open: 9 * 60,
      close: 21 * 60 + 30,
    });
  });
  it("falls back to the whole day when nobody works and the branch is shut", () => {
    expect(dayWindow(null, [{ hours: null }])).toEqual({ open: 0, close: 24 * 60 });
  });
  it("snaps inside a 7-to-midnight day and never past its close", () => {
    const win = { open: 7 * 60, close: 24 * 60 };
    expect(snapStart(0, 1360, 30, win)).toBe(7 * 60);
    expect(snapStart(5000, 1360, 30, win)).toBe(24 * 60 - 30); // the last slot before midnight
    expect(slotAt(1359, 1360, win)).toBe(23 * 60 + 45);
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

// The server sends the doctor's whole day as busy starts, from every branch and every counter, so
// the time list knows about bookings this screen never loaded (Main, 6 Dec).
describe("a doctor's busy list", () => {
  const WIN = { open: 9 * 60, close: 12 * 60 };
  const COL = { hours: { start: "09:00", end: "12:00", break_start: null, break_end: null }, busy: [] as string[] };
  const hourTaken = { ...COL, busy: ["10:00", "10:15", "10:30", "10:45"] };
  // 10:00 to 11:00 in Cairo is 08:00 to 09:00 UTC in December.
  const visit = {
    id: 7, doctor: { id: 10 }, status: "booked",
    start: "2026-12-07T08:00:00Z", end: "2026-12-07T09:00:00Z",
  };

  it("refuses a start the server says is taken, with no visit in the payload to say it", () => {
    const slots = daySlots("2026-12-07", 10, hourTaken, WIN, [], 30);
    expect(slots.find((s) => s.start === 10 * 60)?.taken).toBe(true);
    expect(slots.find((s) => s.start === 10 * 60 + 30)?.taken).toBe(true);
    // Half-open: a visit ending exactly when the busy hour starts does not clash with it.
    expect(slots.find((s) => s.start === 9 * 60 + 30)?.taken).toBe(false);
    expect(slots.find((s) => s.start === 11 * 60)?.taken).toBe(false);
  });

  it("does not let the visit being edited block itself", () => {
    const slots = daySlots("2026-12-07", 10, { ...COL, busy: [...hourTaken.busy, "11:00"] }, WIN, [visit], 30, 7);
    expect(slots.find((s) => s.start === 10 * 60)?.taken).toBe(false);
    // The hour after it still belongs to someone else, and a visit running into it clashes.
    expect(slots.find((s) => s.start === 10 * 60 + 45)?.taken).toBe(true);
  });

  it("refuses a start exactly on a busy start, and allows one that ends on it", () => {
    // One busy start on its own: four in a row would make the next chip taken either way, so the
    // boundary would never be exercised (reviewer's probe, 6 Dec).
    const single = { ...COL, busy: ["10:00"] };
    const slots = daySlots("2026-12-07", 10, single, WIN, [], 15);
    expect(slots.find((s) => s.start === 10 * 60)?.taken).toBe(true);
    expect(slots.find((s) => s.start === 9 * 60 + 45)?.taken).toBe(false);
    expect(slots.find((s) => s.start === 10 * 60 + 15)?.taken).toBe(false);
  });

  it("draws only the busy starts the grid is not already drawing as a visit", () => {
    expect(busyBands(10, ["10:00", "10:15", "10:30", "10:45", "11:00"], [visit])).toEqual([
      { start: 11 * 60, hidden: false },
    ]);
    // Another doctor's visit at the same time covers nothing of this doctor's busy list.
    expect(busyBands(11, ["10:00"], [visit])).toEqual([{ start: 10 * 60, hidden: false }]);
    expect(busyBands(10, undefined, [visit])).toEqual([]);
  });

  it("keeps the band when the filter hides the visit that fills it", () => {
    // The filter is about what a person wants to look at, not about whether the doctor is free.
    expect(busyBands(10, ["10:00"], [visit], "done")).toEqual([{ start: 10 * 60, hidden: true }]);
    expect(busyBands(10, ["10:00"], [visit], "all")).toEqual([]);
    expect(busyBands(10, ["10:00"], [visit], "booked")).toEqual([]);
  });
});
