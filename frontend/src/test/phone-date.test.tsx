import { render } from "@testing-library/react";

import { PhoneDate } from "../design-system/PhoneDate";

/** A phone date shows the day and the month, and its year only when the year is not this one: a
 *  request from last December must not read as this December on a screen where money is approved
 *  (hosting, 7 Dec). The hiding is CSS at phone width, so the year is always in the DOM and this
 *  test can say which years are allowed to disappear. */
const thisYear = new Intl.DateTimeFormat("en-CA", { year: "numeric", timeZone: "Africa/Cairo" })
  .format(new Date())
  .slice(0, 4);
const lastYear = String(Number(thisYear) - 1);

describe("a date in a money table", () => {
  it("writes the day and the month in Arabic with Latin digits", () => {
    const { container } = render(<PhoneDate iso="2026-12-06" />);
    expect(container.textContent).toContain("ديسمبر");
    expect(container.textContent).toContain("6");
  });

  it("marks this year's dates as the ones a phone may drop", () => {
    const { container } = render(<PhoneDate iso={`${thisYear}-12-06`} />);
    const year = container.querySelector(".date__year");
    expect(year?.textContent).toContain(thisYear);
    expect(year?.classList.contains("date__year--current")).toBe(true);
  });

  it("never marks an older year, so the year stays on the screen", () => {
    const { container } = render(<PhoneDate iso={`${lastYear}-12-06`} />);
    const year = container.querySelector(".date__year");
    expect(year?.textContent).toContain(lastYear);
    expect(year?.classList.contains("date__year--current")).toBe(false);
  });

  it("a missing date is a dash, not a year zero", () => {
    const { container } = render(<PhoneDate iso={null} />);
    expect(container.textContent).toBe("—");
  });
});
