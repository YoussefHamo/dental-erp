import { act, fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";

import { ar } from "../i18n/ar";
import { DayCalendar } from "../features/appointments/components/DayCalendar";
import type { Appointment, DoctorColumn } from "../features/appointments/types";

// jsdom has no PointerEvent; a mouse event carries the coordinates the component reads.
class TestPointerEvent extends MouseEvent {
  pointerId = 1;
}
(globalThis as unknown as { PointerEvent: typeof TestPointerEvent }).PointerEvent = TestPointerEvent;

const hours = { start: "09:00", end: "17:00", break_start: "13:00", break_end: "14:00", clinic_number: 12, clinic: 3, clinic_name: "عيادة 12 كبار" };
const doctors: DoctorColumn[] = [
  { id: 10, full_name: "د. أحمد", hours, busy: [] },
  { id: 11, full_name: "د. سلمى", hours, busy: [] },
  { id: 12, full_name: "د. منى", hours: null, busy: [] },
];
const appt = (id: number, doctor: number, hh: number, mm: number, minutes: number, status: Appointment["status"] = "booked"): Appointment => {
  const start = new Date(Date.UTC(2026, 11, 7, hh - 2, mm));
  return {
    id, status, reason: "كشف", notes: "", doctor: { id: doctor, full_name: "x" }, branch: { id: 1, code: "MI" },
    patient: { id: id + 100, full_name: `مريض ${id}`, file_number: `MI-00000${id}`, phone: "+201002748815" },
    start: start.toISOString(), end: new Date(start.getTime() + minutes * 60000).toISOString(),
  };
};

const COL_H = 1120; // 56 rows x 20px: the 9-to-11 window these tests draw
function mockGeometry() {
  const rect = (left: number, top: number, width: number, height: number) =>
    ({ left, top, width, height, right: left + width, bottom: top + height, x: left, y: top, toJSON: () => ({}) }) as DOMRect;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    if (this.dataset.doctor) return rect(100 + (Number(this.dataset.doctor) - 10) * 300, 0, 300, COL_H);
    if (this.classList.contains("appt")) {
      const col = this.parentElement as HTMLElement;
      const left = 100 + (Number(col.dataset.doctor) - 10) * 300;
      const start = Number(this.style.getPropertyValue("--start")) * 20;
      const span = Number(this.style.getPropertyValue("--span")) * 20;
      return rect(left + 3, start, 294, span);
    }
    return rect(0, 0, 0, 0);
  });
}

function setup(over: Partial<React.ComponentProps<typeof DayCalendar>> = {}) {
  const props = {
    day: "2026-12-07", doctors, appointments: [appt(1, 10, 10, 0, 30), appt(2, 11, 15, 0, 60, "done")],
    filter: "all" as const, now: new Date("2026-12-07T06:00:00Z"), isToday: false, canEdit: true,
    window: { open: 9 * 60, close: 23 * 60 },
    onMove: vi.fn(), onBook: vi.fn(), onOpen: vi.fn(), ...over,
  };
  render(<DayCalendar {...props} />);
  return props;
}
const block = (id: number) => document.querySelector(`.appt[data-id="${id}"]`) as HTMLElement;
const ptr = (type: string, x: number, y: number) =>
  act(() => void window.dispatchEvent(new PointerEvent(type, { clientX: x, clientY: y, bubbles: true })));
const down = (el: Element, x: number, y: number) => fireEvent(el, new PointerEvent("pointerdown", { clientX: x, clientY: y, button: 0, bubbles: true }));

beforeEach(mockGeometry);
afterEach(() => vi.restoreAllMocks());

describe("day calendar", () => {
  it("lays blocks out on the 15-minute grid with the status colour class", () => {
    setup();
    expect(block(1).style.getPropertyValue("--start")).toBe("4"); // 10:00 is 4 rows after 09:00
    expect(block(1).style.getPropertyValue("--span")).toBe("2");
    expect(block(1)).toHaveClass("appt--booked");
    expect(block(2)).toHaveClass("appt--done");
    expect(screen.getAllByText("10:00 AM").length).toBeGreaterThan(0); // the chip, and the 10 AM gutter hour is its own label
  });

  it("draws a branch that opens at 7 and closes at midnight, with the last visit at the bottom", () => {
    const late = appt(3, 10, 23, 30, 30);
    setup({
      window: { open: 7 * 60, close: 24 * 60 },
      appointments: [appt(1, 10, 7, 0, 30), late],
    });
    const labels = Array.from(document.querySelectorAll(".hour-label")).map((el) => el.textContent);
    expect(labels[0]).toBe("7 AM");
    expect(labels[labels.length - 1]).toBe("11 PM");
    expect(labels).not.toContain("12 AM");
    expect(block(1).style.getPropertyValue("--start")).toBe("0"); // 07:00 is the first row
    expect(block(3).style.getPropertyValue("--start")).toBe("66"); // 23:30, 66 rows after 07:00
    expect(block(3).style.getPropertyValue("--span")).toBe("2");
    // The grid is as tall as the day it draws: 68 quarter hours, not the old 56.
    expect(document.querySelector(".cal")).toHaveStyle({ "--rows": "68" });
  });

  it("gives a visit that ends at midnight its real length, not a negative one", () => {
    setup({
      window: { open: 7 * 60, close: 24 * 60 },
      appointments: [appt(4, 10, 23, 30, 30)],
    });
    expect(block(4).style.getPropertyValue("--span")).toBe("2");
    expect(block(4).textContent).toContain("30");
  });

  it("drag to another doctor and time snaps to 15 minutes and reports the move on release", () => {
    const p = setup();
    down(block(1), 150, 85); // grab 5px below the top of the 10:00 block (y=80)
    ptr("pointermove", 450, 85 + 176);
    expect(screen.getByTestId("ghost")).toHaveAttribute("data-start", "12:15"); // 261-5=256px -> 192 min after 09:00 -> 12:12 -> 12:15
    ptr("pointerup", 450, 85 + 176);
    expect(p.onMove).toHaveBeenCalledWith(expect.objectContaining({ id: 1 }), 11, 12 * 60 + 15, 30);
    expect(p.onOpen).not.toHaveBeenCalled();
  });

  it("a plain click opens the appointment and does not move it", () => {
    const p = setup();
    down(block(1), 150, 85);
    ptr("pointerup", 151, 86);
    expect(p.onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: 1 }));
    expect(p.onMove).not.toHaveBeenCalled();
  });

  it("dropping back where it started changes nothing", () => {
    const p = setup();
    down(block(1), 150, 85);
    ptr("pointermove", 150, 140);
    ptr("pointermove", 150, 85);
    ptr("pointerup", 150, 85);
    expect(p.onMove).not.toHaveBeenCalled();
  });

  it("a drop past closing time is held inside the day, then refused: the doctor works until 17:00", () => {
    const onRefuse = vi.fn();
    const p = setup({ onRefuse });
    down(block(1), 150, 85);
    ptr("pointermove", 150, 4000);
    ptr("pointerup", 150, 4000);
    expect(p.onMove).not.toHaveBeenCalled();
    expect(onRefuse).toHaveBeenCalledTimes(1);
  });

  it("a drop onto a doctor with no hours that day is refused in the browser", () => {
    const onRefuse = vi.fn();
    const p = setup({ onRefuse });
    down(block(1), 150, 85);
    ptr("pointermove", 750, 85 + 176); // third column, no hours
    ptr("pointerup", 750, 85 + 176);
    expect(p.onMove).not.toHaveBeenCalled();
    expect(onRefuse).toHaveBeenCalledTimes(1);
  });

  it("a drop into the break is refused", () => {
    const onRefuse = vi.fn();
    const p = setup({ onRefuse });
    down(block(1), 150, 85);
    ptr("pointermove", 150, 85 + 80 * 2 + 80); // 13:00-ish
    ptr("pointerup", 150, 85 + 80 * 2 + 80);
    expect(p.onMove).not.toHaveBeenCalled();
    expect(onRefuse).toHaveBeenCalled();
  });

  it("resizing by the bottom edge changes the duration to an allowed value", () => {
    const p = setup();
    const handle = screen.getByTestId("resize-1");
    down(handle, 150, 118); // bottom edge of the 10:00-10:30 block (y=120)
    ptr("pointermove", 150, 160); // 11:00
    expect(screen.getByTestId("ghost")).toHaveAttribute("data-dur", "60");
    ptr("pointerup", 150, 160);
    expect(p.onMove).toHaveBeenCalledWith(expect.objectContaining({ id: 1 }), 10, 10 * 60, 60);
  });

  it("finished, cancelled and read-only blocks cannot be dragged or resized", () => {
    const p = setup();
    expect(screen.queryByTestId("resize-2")).toBeNull();
    down(block(2), 450, 1000);
    ptr("pointermove", 450, 1100);
    ptr("pointerup", 450, 1100);
    expect(p.onMove).not.toHaveBeenCalled();
  });

  it("a doctor without booking rights gets no drag handles", () => {
    const p = setup({ canEdit: false });
    expect(screen.queryByTestId("resize-1")).toBeNull();
    down(block(1), 150, 85);
    ptr("pointermove", 450, 300);
    ptr("pointerup", 450, 300);
    expect(p.onMove).not.toHaveBeenCalled();
  });

  it("clicking an empty slot books that doctor at that quarter hour", () => {
    const p = setup();
    fireEvent.click(screen.getByTestId("col-11"), { clientY: 169 });
    expect(p.onBook).toHaveBeenCalledWith(11, 11 * 60);
  });

  it("a day off column cannot be booked and says so", () => {
    const p = setup();
    fireEvent.click(screen.getByTestId("col-12"), { clientY: 169 });
    expect(p.onBook).not.toHaveBeenCalled();
    expect(screen.getByText("إجازة")).toBeInTheDocument();
  });

  it("a click on a block does not also book the slot underneath", () => {
    const p = setup();
    fireEvent.click(block(1));
    expect(p.onBook).not.toHaveBeenCalled();
  });

  it("filters by status", () => {
    setup({ filter: "done" });
    expect(block(1)).toBeNull();
    expect(block(2)).not.toBeNull();
  });

  it("marks late visits only today and only while still booked or confirmed", () => {
    setup({ isToday: true, now: new Date("2026-12-07T09:00:00Z"), appointments: [appt(1, 10, 10, 0, 30), appt(3, 10, 11, 0, 30, "arrived"), appt(4, 10, 16, 0, 30)] });
    expect(block(1)).toHaveClass("appt--late"); // 10:00 Cairo is 08:00Z, now 11:00 Cairo
    expect(block(3)).not.toHaveClass("appt--late");
    expect(block(4)).not.toHaveClass("appt--late"); // still ahead
  });
});

describe("times taken outside this screen", () => {
  it("draws a doctor's busy starts, and does not draw one twice where a visit already sits", () => {
    setup({
      doctors: [
        { id: 10, full_name: "د. أحمد", hours, busy: ["10:00", "12:00"] },
        { id: 11, full_name: "د. سلمى", hours, busy: [] },
        { id: 12, full_name: "د. منى", hours: null, busy: [] },
      ],
    });
    // 12:00 is booked somewhere this payload never loaded: the column must not read as free there.
    expect(screen.getByTestId("busy-10-12:00")).toBeTruthy();
    // 10:00 is already drawn as a visit, so a band under it would say the same thing twice.
    expect(screen.queryByTestId("busy-10-10:00")).toBeNull();
  });

  it("keeps the band when the filter hides the visit that fills it, and says why", () => {
    const busy = { id: 10, full_name: "د. أحمد", hours, busy: ["10:00"] };
    // Filtering to another status hides the 10:00 visit; the time is still taken, so the band
    // stays and carries the reason rather than being an unexplained block.
    const { unmount } = render(
      <DayCalendar
        day="2026-12-07" doctors={[busy]} appointments={[appt(1, 10, 10, 0, 30)]} filter="done"
        now={new Date("2026-12-07T06:00:00Z")} isToday={false} canEdit
        window={{ open: 9 * 60, close: 23 * 60 }} onMove={vi.fn()} onBook={vi.fn()} onOpen={vi.fn()}
      />,
    );
    const band = screen.getByTestId("busy-10-10:00");
    expect(band).toHaveAttribute("title", ar["booking.busy_filtered"]);
    unmount();
  });
});
