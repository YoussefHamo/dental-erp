import { describe, expect, it, vi } from "vitest";

import { demographicsSchema, demographicsPayload } from "../features/patients/schema";
import {
  dmyToIso, formatPhone, isoToDmy, localToday, maskDmy,
} from "../features/patients/validation";

const base = { full_name: "نورهان سيد عبد الحميد", phone_raw: "01002748815", phone2_raw: "", national_id: "", gender: "female", address: "", source: "", corporate: false, company: "", medical_card_number: "", coverage_percent: "100", payer_change_reason: "" };

describe("dates are day/month/year", () => {
  it("round-trips and never uses US order", () => {
    expect(isoToDmy("1992-03-14")).toBe("14/03/1992");
    expect(dmyToIso("14/03/1992")).toBe("1992-03-14");
    expect(dmyToIso("03/14/1992")).toBeNull(); // month 14 does not exist: rejected, not swapped
    expect(dmyToIso("31/02/2020")).toBeNull();
  });
  it("masks digits as they are typed", () => {
    expect(maskDmy("14031992")).toBe("14/03/1992");
    expect(maskDmy("1403")).toBe("14/03");
    expect(maskDmy("١٤٠٣١٩٩٢")).toBe("14/03/1992");
  });
  it("sends ISO to the API", () => {
    expect(demographicsPayload({ birth_date: "14/03/1992" }).birth_date).toBe("1992-03-14");
    expect(demographicsPayload({ birth_date: "" }).birth_date).toBeNull();
  });
  it("accepts today's local date just after local midnight", () => {
    // 00:30 on 4 Dec by the local clock; toISOString() would still say 3 Dec in Cairo (UTC+2).
    const justAfterMidnight = new Date(2026, 11, 4, 0, 30);
    expect(localToday(justAfterMidnight)).toBe("2026-12-04");
    vi.useFakeTimers();
    vi.setSystemTime(justAfterMidnight);
    const result = demographicsSchema.safeParse({ ...base, birth_date: "04/12/2026" });
    vi.useRealTimers();
    expect(result.success).toBe(true);
  });
  it("rejects a future birth date", () => {
    const result = demographicsSchema.safeParse({ ...base, birth_date: "01/01/2999" });
    expect(result.success).toBe(false);
  });
});

describe("phone display uses the local grouping", () => {
  it("shows 0100 274 8815", () => {
    expect(formatPhone("+201002748815")).toBe("0100 274 8815");
    expect(formatPhone("+20212345678")).toBe("+20212345678");
    expect(formatPhone("")).toBe("");
  });
});
