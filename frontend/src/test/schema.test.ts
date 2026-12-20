import { describe, expect, it } from "vitest";

import { bookingSchema, normalizeEgyptianMobile, quickPatientSchema } from "../features/appointments/schema";

describe("Appointments & quick-patient schemas", () => {
  it("normalizes Egyptian mobile formats including Arabic-Indic digits", () => {
    expect(normalizeEgyptianMobile("01001234567")).toBe("+201001234567");
    expect(normalizeEgyptianMobile("٠١٠٠ ١٢٣ ٤٥٦٧")).toBe("+201001234567");
    expect(normalizeEgyptianMobile("+20 122 333 4445")).toBe("+201223334445");
    expect(normalizeEgyptianMobile("01301234567")).toBeNull();
    expect(normalizeEgyptianMobile("abc")).toBeNull();
  });

  it("validates quickPatientSchema mirroring backend rules", () => {
    expect(quickPatientSchema.safeParse({ full_name: "أحمد علي", phone: "01001234567" }).success).toBe(true);
    expect(quickPatientSchema.safeParse({ full_name: "أ", phone: "01001234567" }).success).toBe(false);
    expect(quickPatientSchema.safeParse({ full_name: "أحمد علي", phone: "12345" }).success).toBe(false);
  });

  it("accepts only the 6 allowed appointment durations", () => {
    const base = {
      patient: 1,
      doctor: 2,
      clinic: null,
      date: "2026-12-23",
      start_minutes: 600,
      notes: "",
    };
    expect(bookingSchema.safeParse({ ...base, duration_minutes: 45 }).success).toBe(true);
    expect(bookingSchema.safeParse({ ...base, duration_minutes: 25 }).success).toBe(false);
  });
});
