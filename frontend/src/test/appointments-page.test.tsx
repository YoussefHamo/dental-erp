import { screen, waitFor, within } from "@testing-library/react";

import { scrollColumnIntoView } from "../features/appointments/components/DayCalendar";
import userEvent from "@testing-library/user-event";

import { authError, http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = { ...receptionMe, permissions: ["appointments.read", "appointments.write", "patients.read", "branches.read"] };
const hours = { start: "09:00", end: "17:00", break_start: "13:00", break_end: "14:00", clinic_number: 12 };
const person = (id: number, name: string) => ({ id, full_name: name, file_number: `MI-00000${id}`, phone: "+201002748815" });
const appt = (id: number, status: string, startZ: string, endZ: string) => ({
  id, status, reason: "كشف", notes: "", doctor: { id: 10, full_name: "د. أحمد" }, branch: { id: 1, code: "MI" },
  patient: person(id, `مريض ${id}`), start: startZ, end: endZ,
});

let schedule: Record<string, unknown>;
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-07T09:00:00Z") }); // 11:00 in Cairo
  schedule = {
    date: "2026-12-07", branch: { id: 1, code: "MI" },
    doctors: [{ id: 10, full_name: "د. أحمد", hours }],
    appointments: [appt(1, "booked", "2026-12-07T07:00:00Z", "2026-12-07T07:30:00Z")],
    waiting_count: 3,
    counter: null,
    counters: [],
    my_counter_id: null,
    waiting: [1, 2, 3].map((n) => ({ id: n, position: n, patient: person(20 + n, `منتظر ${n}`), preferred_doctor: null, note: "", since: "2026-12-07T08:00:00Z" })),
  };
  server.use(
    http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
    http.get("/api/v1/patients/", () => HttpResponse.json({ next: null, previous: null, results: [], other_branches: [] })),
    http.get("/api/v1/schedule/", () => HttpResponse.json(schedule)),
  );
});
afterEach(() => vi.useRealTimers());

const loaded = () => screen.findByText("منتظر 1");
const user = () => userEvent.setup({ advanceTimers: () => undefined });

describe("the day as a list, and كل العيادات as a summary", () => {
  const two = () => {
    schedule = {
      ...schedule,
      doctors: [
        { id: 10, full_name: "د. أحمد", hours: { ...hours, clinic: 3, clinic_name: "عيادة 1 كبار" } },
        { id: 11, full_name: "د. سلمى", hours: { ...hours, clinic: 4, clinic_name: "عيادة 2 كبار" } },
      ],
      appointments: [
        appt(2, "booked", "2026-12-07T09:00:00Z", "2026-12-07T09:15:00Z"),
        appt(1, "booked", "2026-12-07T07:00:00Z", "2026-12-07T07:30:00Z"),
      ],
      counters: [
        { id: 4, name: "كونتر 1", sort_order: 0, clinic_ids: [3] },
        { id: 5, name: "كونتر 2", sort_order: 1, clinic_ids: [4] },
      ],
    };
    // The server echoes the counter it drew, which is what the strip presses.
    server.use(
      http.get("/api/v1/schedule/", ({ request }) => {
        const asked = new URL(request.url).searchParams.get("counter");
        const row = (schedule.counters as { id: number; name: string }[]).find(
          (c) => String(c.id) === asked,
        );
        return HttpResponse.json({ ...schedule, counter: row ?? null });
      }),
    );
  };

  it("the list shows the day in time order, earliest first", async () => {
    two();
    renderApp("/appointments");
    await loaded();
    await user().click(screen.getByRole("button", { name: "قائمة" }));
    const rows = await screen.findAllByRole("listitem");
    const times = rows.map((r) => r.querySelector(".daylist__time")?.textContent);
    // 07:00Z is 9:00 AM in Cairo and 09:00Z is 11:00 AM: the earlier visit comes first.
    expect(times.slice(0, 2)).toEqual(["9:00 AM", "11:00 AM"]);
  });

  it("كل العيادات is one row per clinic with its count, and a row opens that clinic's counter", async () => {
    two();
    renderApp("/appointments?counter=all");
    await loaded();
    const summary = await screen.findByRole("region", { name: "كل العيادات" });
    const rows = within(summary).getAllByRole("button");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("عيادة 1 كبار");
    expect(rows[0]?.querySelector(".clinics__count")?.textContent).toBe("2");
    await user().click(rows[1] as HTMLElement);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "كونتر 2" })).toHaveAttribute("aria-pressed", "true"),
    );
  });

  it("clinics read in their own order, not the alphabet's", async () => {
    schedule = {
      ...schedule,
      doctors: [
        { id: 12, full_name: "د. أ", hours: { ...hours, clinic: 9, clinic_name: "عيادة 10 كبار" } },
        { id: 11, full_name: "د. ب", hours: { ...hours, clinic: 4, clinic_name: "عيادة 2 كبار" } },
        { id: 10, full_name: "د. ج", hours: { ...hours, clinic: 3, clinic_name: "عيادة 2 بيدو" } },
      ],
      appointments: [],
    };
    renderApp("/appointments?counter=all");
    await loaded();
    const summary = await screen.findByRole("region", { name: "كل العيادات" });
    const names = within(summary)
      .getAllByRole("button")
      .map((b) => b.querySelector(".clinics__name")?.textContent);
    // 2 بيدو, 2 كبار, 10 كبار: a text sort puts 10 first, which is the order that made nineteen
    // clinics unreadable in the demo.
    expect(names).toEqual(["عيادة 2 بيدو", "عيادة 2 كبار", "عيادة 10 كبار"]);
  });

  it("a summary row counts the chips its column draws, cancellations named beside it", async () => {
    two();
    schedule = {
      ...schedule,
      appointments: [
        ...(schedule.appointments as unknown[]),
        appt(3, "cancelled", "2026-12-07T10:00:00Z", "2026-12-07T10:15:00Z"),
      ],
    };
    renderApp("/appointments?counter=all");
    await loaded();
    const summary = await screen.findByRole("region", { name: "كل العيادات" });
    const rows = within(summary).getAllByRole("button");
    // The column keeps the cancelled visit in its slot, so the row that opens it counts it and
    // names it beside the number, the way the day's counter line does (Main, 6 Dec). The row said
    // 35 while the column it opened showed 36 in the demo.
    expect(rows[0]?.querySelector(".clinics__count")?.textContent?.replace(/\s+/g, " ").trim()).toBe(
      "3 · 1 ملغي",
    );
    // The number is every chip the column draws - two live and the cancelled one - so the row and
    // the column it opens can never disagree again.
  });

  it("pressing a clinic row brings that clinic's column into view, and only the grid moves", async () => {
    two();
    // scrollIntoView scrolls the page as well as the grid, which on a phone took the day's own
    // head off the screen; the grid's own scroller is what moves now, so the page must not.
    const pageJump = vi.fn();
    Element.prototype.scrollIntoView = pageJump;
    renderApp("/appointments?counter=all");
    await loaded();
    const summary = await screen.findByRole("region", { name: "كل العيادات" });
    const rows = within(summary).getAllByRole("button");
    await user().click(rows[1] as HTMLElement);
    // The row promised عيادة 2 كبار; the grid opens on its counter with that clinic's column.
    await waitFor(() => expect(document.querySelector(".cal__col")).not.toBeNull());
    expect(pageJump).not.toHaveBeenCalled();
  });

  it("the list names its columns and says the status in words", async () => {
    two();
    renderApp("/appointments");
    await loaded();
    await user().click(screen.getByRole("button", { name: "قائمة" }));
    await screen.findAllByRole("listitem");
    const head = document.querySelector(".daylist__head");
    for (const label of ["المريض", "الدكتور", "عيادة", "المدة", "الحالة"]) {
      expect(head?.textContent).toContain(label);
    }
    const row = document.querySelector(".daylist__row");
    expect(row?.querySelector(".daylist__status")?.textContent).toContain("محجوز");
    expect(row?.querySelector(".daylist__len")?.textContent).toContain("30");
  });
});

describe("which counter the day opens on", () => {
  // Youssef, 6 Dec: the whole-branch grid is unreadable at volume, so the day opens on the counter
  // the person is working - and someone with no counter lands on the branch's first one, never on
  // the eighteen-column view.
  const withCounters = (my: number | null) => {
    schedule = {
      ...schedule,
      counters: [
        { id: 4, name: "كونتر بيدو", sort_order: 0, clinic_ids: [1, 2] },
        { id: 5, name: "كونتر 1", sort_order: 1, clinic_ids: [3, 4, 5, 6] },
      ],
      my_counter_id: my,
    };
    const asked: string[] = [];
    server.use(
      http.get("/api/v1/schedule/", ({ request }) => {
        const url = new URL(request.url);
        asked.push(request.url);
        const askedCounter = url.searchParams.get("counter");
        // The server echoes the counter it drew, which is what the strip presses.
        const row = (schedule.counters as { id: number; name: string }[]).find(
          (c) => String(c.id) === askedCounter,
        );
        return HttpResponse.json({ ...schedule, counter: row ?? null });
      }),
    );
    return asked;
  };

  it("opens on the counter the person's shift is on", async () => {
    const asked = withCounters(5);
    renderApp("/appointments");
    await waitFor(() => expect(asked.some((u) => u.includes("counter=5"))).toBe(true));
    const pressed = await screen.findByRole("button", { name: "كونتر 1" });
    expect(pressed).toHaveAttribute("aria-pressed", "true");
  });

  it("gives someone with no counter the branch's first one", async () => {
    const asked = withCounters(null);
    renderApp("/appointments");
    await waitFor(() => expect(asked.some((u) => u.includes("counter=4"))).toBe(true));
  });
});

describe("booking page", () => {
  it("shows the number waiting, in order, and the rail link", async () => {
    renderApp("/appointments");
    await loaded();
    expect(screen.getByTestId("waiting-count")).toHaveTextContent("3");
    const list = document.getElementById("wlList") as HTMLElement;
    expect(within(list).getByText("منتظر 1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "المواعيد" })).toHaveAttribute("href", "/appointments");
  });

  it("the day reads as words, not as digits that could be read either way round", async () => {
    renderApp("/appointments");
    expect(await screen.findByText("7 ديسمبر 2026")).toBeInTheDocument();
    expect(screen.queryByText("07/12/2026")).toBeNull();
  });

  it("lists a visit whose time has passed as late, without any status change", async () => {
    renderApp("/appointments");
    await loaded();
    const list = document.getElementById("wlList") as HTMLElement;
    await waitFor(() => expect(within(list).getByText(/متأخرين عن ميعادهم/)).toBeInTheDocument());
    expect(within(list).getByText("مريض 1")).toBeInTheDocument();
    expect(document.querySelector(".appt--booked")).toHaveClass("appt--late");
  });

  it("promote books the chosen slot on the waiting day and sends the entry id", async () => {
    let body: Record<string, unknown> = {};
    server.use(http.post("/api/v1/waitlist/2/promote/", async ({ request }) => {
      body = (await request.json()) as Record<string, unknown>;
      return HttpResponse.json(appt(9, "booked", "2026-12-07T12:00:00Z", "2026-12-07T12:30:00Z"), { status: 201 });
    }));
    renderApp("/appointments");
    await loaded();
    const u = user();
    await u.click(screen.getByRole("button", { name: "حجز ميعاد منتظر 2" }));
    const dlg = await screen.findByRole("dialog");
    await u.click(within(dlg).getByRole("button", { name: /^2:00 PM$/ }));
    await u.click(within(dlg).getByRole("button", { name: "حجز الميعاد" }));
    await waitFor(() => expect(body).toMatchObject({ doctor: 10, start: "2026-12-07T12:00:00.000Z", end: "2026-12-07T12:30:00.000Z" }));
  });

  it("offers the doctor's day cut to the branch's hours: a 7-to-midnight branch lists 7:00 AM on", async () => {
    const openAllDay = { start: "07:00", end: "00:00", break_start: null, break_end: null, clinic_number: 12 };
    schedule = {
      ...schedule,
      hours: { open: "07:00", close: "00:00", is_default: false },
      doctors: [{ id: 10, full_name: "د. أحمد", hours: openAllDay }],
    };
    renderApp("/appointments");
    await loaded();
    const labels = Array.from(document.querySelectorAll(".hour-label")).map((el) => el.textContent);
    expect(labels[0]).toBe("7 AM");
    expect(labels[labels.length - 1]).toBe("11 PM");

    const u = user();
    await u.click(screen.getByRole("button", { name: "حجز موعد" }));
    const dlg = await screen.findByRole("dialog");
    const chips = Array.from(dlg.querySelectorAll(".slot-picker button"));
    expect(chips[0]?.textContent).toContain("7:00 AM");
    expect(chips[chips.length - 1]?.textContent).toContain("11:30 PM"); // 23:30 + 30 ends at midnight
  });

  it("shows a time someone already holds in yellow, says it is booked, and will not pick it", async () => {
    // A 45-minute visit at 9:30. A 60-minute booking at 9:00 or 9:15 would land on it: overlap,
    // not equality, is what makes a time taken.
    schedule = {
      ...schedule,
      hours: { open: "07:00", close: "00:00", is_default: false },
      doctors: [{ id: 10, full_name: "د. أحمد", hours: { start: "07:00", end: "00:00", break_start: null, break_end: null, clinic_number: 12 } }],
      appointments: [appt(7, "confirmed", "2026-12-07T07:30:00Z", "2026-12-07T08:15:00Z")],
    };
    renderApp("/appointments");
    await loaded();
    const u = user();
    await u.click(screen.getByRole("button", { name: "حجز موعد" }));
    const dlg = await screen.findByRole("dialog");
    await u.selectOptions(within(dlg).getByLabelText(/المدة/), "60");
    const chip = (label: string) =>
      Array.from(dlg.querySelectorAll(".slot-picker button")).find((b) => b.textContent?.startsWith(label)) as HTMLButtonElement;
    for (const label of ["9:00 AM", "9:15 AM", "9:30 AM"]) {
      expect(chip(label)).toBeDisabled();
      expect(chip(label)).toHaveClass("slot-chip--booked");
      expect(chip(label).textContent).toContain("محجوز");
    }
    expect(chip("10:15 AM")).toBeEnabled(); // ends 11:15, clear of the 9:30-10:15 visit
    expect(chip("8:15 AM")).toBeEnabled(); // ends 9:15, before it starts
    expect(chip("8:45 AM")).toBeDisabled(); // ends 9:45, lands on it
    await u.click(chip("10:15 AM"));
    expect(chip("10:15 AM")).toHaveAttribute("aria-pressed", "true");
  });

  it("offers a 10-to-6 branch 10:00 AM to 5:30 PM, not the old 9 to 11 list", async () => {
    schedule = {
      ...schedule,
      hours: { open: "10:00", close: "18:00", is_default: false },
      doctors: [{ id: 10, full_name: "د. أحمد", hours: { start: "10:00", end: "18:00", break_start: null, break_end: null, clinic_number: 12 } }],
      appointments: [],
    };
    renderApp("/appointments");
    await loaded();
    const u = user();
    await u.click(screen.getByRole("button", { name: "حجز موعد" }));
    const dlg = await screen.findByRole("dialog");
    const times = Array.from(dlg.querySelectorAll(".slot-picker button")).map((b) => b.textContent);
    expect(times[0]).toContain("10:00 AM");
    expect(times[times.length - 1]).toContain("5:30 PM");
    expect(times.join(" ")).not.toContain("9:00 AM");
    expect(times.join(" ")).not.toContain("11:00 PM");
  });

  it("a taken slot is explained, the pick is cleared and the person stays on the list", async () => {
    server.use(http.post("/api/v1/waitlist/1/promote/", () => authError("slot_taken", 409)));
    renderApp("/appointments");
    await loaded();
    const u = user();
    await u.click(screen.getByRole("button", { name: "حجز ميعاد منتظر 1" }));
    const dlg = await screen.findByRole("dialog");
    const chips = Array.from(dlg.querySelectorAll(".slot-picker button")) as HTMLButtonElement[];
    const free = chips.find((b) => !b.disabled);
    expect(free).toBeDefined();
    await u.click(free as HTMLButtonElement);
    await u.click(within(dlg).getByRole("button", { name: "حجز الميعاد" }));
    expect(await within(dlg).findByRole("alert")).toHaveTextContent("محجوز بالفعل");
    // Nothing stays picked: pressing save again must not book a time nobody chose.
    expect(dlg.querySelector(".slot-chip.is-picked")).toBeNull();
    expect(within(dlg).getByRole("button", { name: "حجز الميعاد" })).toBeDisabled();
    expect(screen.getByTestId("waiting-count")).toHaveTextContent("3");
  });

  it("a booking refused for a clash clears the time and will not save until she picks again", async () => {
    // The reason has to be on screen in the window the person is using, so it lives in the dialog's
    // foot beside the save button and is scrolled into view when it appears (Youssef, 6 Dec).
    let scrolled = 0;
    Element.prototype.scrollIntoView = () => { scrolled += 1; };
    const patient = { ...person(5, "سالم منصور"), branch: { id: 1, code: "MI" } };
    server.use(
      http.get("/api/v1/patients/", () => HttpResponse.json({ next: null, previous: null, results: [patient], other_branches: [] })),
      http.post("/api/v1/appointments/", () => authError("slot_taken", 409)),
    );
    renderApp("/appointments");
    await loaded();
    const u = user();
    await u.click(screen.getByRole("button", { name: "حجز موعد" }));
    const dlg = await screen.findByRole("dialog");
    await u.click(within(dlg).getByRole("button", { name: "10:00 AM" }));
    expect(dlg.querySelector(".slot-chip.is-picked")).not.toBeNull();
    await u.type(within(dlg).getByPlaceholderText("ابحث باسم المريض أو الكود أو التليفون"), "سالم");
    await u.click(await within(dlg).findByRole("button", { name: /سالم منصور/ }));
    await u.click(within(dlg).getByRole("button", { name: "حفظ الحجز" }));
    const alert = await within(dlg).findByRole("alert");
    expect(alert).toHaveTextContent("محجوز بالفعل");
    // In the foot with the buttons, not in the body that scrolls: at 1280x720 the old place was
    // below the visible part of the dialog, which is why the person saw no reason at all.
    expect(alert.closest(".dlg__foot")).not.toBeNull();
    expect(alert.closest(".dlg__body")).toBeNull();
    expect(scrolled).toBeGreaterThan(0);
    // The words and the focus move together, or a screen reader user hears nothing.
    expect(document.activeElement).toBe(alert);
    expect(dlg.querySelector(".slot-chip.is-picked")).toBeNull();
    expect(within(dlg).getByRole("button", { name: "حفظ الحجز" })).toBeDisabled();
    expect(within(dlg).getByRole("button", { name: "10:15 AM" })).toBeEnabled();
    // Picking again clears the warning: it described the time she has left behind.
    await u.click(within(dlg).getByRole("button", { name: "10:15 AM" }));
    expect(within(dlg).queryByRole("alert")).toBeNull();
    expect(dlg.querySelector(".slot-chip.is-picked")).not.toBeNull();
  });

  it("opens the promote dialog with nothing picked, so 7:00 AM is not booked for her", async () => {
    renderApp("/appointments");
    await loaded();
    const u = user();
    await u.click(screen.getByRole("button", { name: "حجز ميعاد منتظر 1" }));
    const dlg = await screen.findByRole("dialog");
    expect(dlg.querySelector(".slot-chip.is-picked")).toBeNull();
    expect(within(dlg).getByRole("button", { name: "حجز الميعاد" })).toBeDisabled();
  });

  it("a failed remove is shown and the person stays on the list", async () => {
    server.use(http.delete("/api/v1/waitlist/2/", () => authError("server_error", 500)));
    renderApp("/appointments");
    await loaded();
    await user().click(screen.getByRole("button", { name: /^إزالة.*منتظر 2/ }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("منتظر 2")).toBeInTheDocument();
  });

  it("adding to the waitlist needs a patient first", async () => {
    renderApp("/appointments");
    await loaded();
    const u = user();
    await u.click(screen.getByRole("button", { name: "إضافة لقائمة الانتظار" }));
    const dlg = await screen.findByRole("dialog");
    await u.click(within(dlg).getByRole("button", { name: "إضافة" }));
    expect(await within(dlg).findByRole("alert")).toHaveTextContent("اختار المريض");
  });

  it("postponing asks for a new date and sends it with the new time", async () => {
    let body: Record<string, unknown> = {};
    server.use(http.post("/api/v1/appointments/1/postpone/", async ({ request }) => {
      body = (await request.json()) as Record<string, unknown>;
      return HttpResponse.json({ postponed: appt(1, "postponed", "2026-12-07T07:00:00Z", "2026-12-07T07:30:00Z"), replacement: appt(5, "booked", "2026-12-08T07:00:00Z", "2026-12-08T07:30:00Z") }, { status: 201 });
    }));
    renderApp("/appointments");
    await loaded();
    const u = user();
    const block = document.querySelector('.appt[data-id="1"]') as HTMLElement;
    block.focus();
    await u.keyboard("{Enter}");
    const dlg = await screen.findByRole("dialog");
    await u.click(within(dlg).getByRole("button", { name: "تأجيل" }));
    const date = within(dlg).getByLabelText(/التاريخ الجديد/);
    expect(date).toHaveValue("08/12/2026");
    await u.clear(date);
    await u.type(date, "10122026");
    expect(date).toHaveValue("10/12/2026");
    await u.click(within(dlg).getByRole("button", { name: "تأجيل وحجز الميعاد الجديد" }));
    await waitFor(() => expect(body).toMatchObject({ start: "2026-12-10T07:00:00.000Z", end: "2026-12-10T07:30:00.000Z", doctor: 10 }));
  });

  it("the visit dialog opens the chart for that visit, carrying its id", async () => {
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: [...me.permissions, "chart.read"] })));
    renderApp("/appointments");
    await loaded();
    const u = user();
    const block = document.querySelector('.appt[data-id="1"]') as HTMLElement;
    block.focus();
    await u.keyboard("{Enter}");
    const dlg = await screen.findByRole("dialog");
    // Reception holds chart.read, so the action is there; it points at the patient file's chart
    // tab with this visit, which is what makes the entry belong to the visit (Youssef, 5 Dec).
    const link = within(dlg).getByTestId("open-chart");
    expect(link).toHaveAttribute("href", "/patients/1?tab=chart&appointment=1");
    expect(link).toHaveTextContent("افتح الشارت");
  });

  it("a role without chart.read sees no chart action on the visit", async () => {
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: ["appointments.read", "appointments.write", "patients.read", "branches.read"] })));
    renderApp("/appointments");
    await loaded();
    const u = user();
    const block = document.querySelector('.appt[data-id="1"]') as HTMLElement;
    block.focus();
    await u.keyboard("{Enter}");
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).queryByTestId("open-chart")).toBeNull();
  });

  it("opens on the counter in the URL, so a refresh leaves reception where they were", async () => {
    const asked: (string | null)[] = [];
    schedule = {
      ...schedule,
      counter: { id: 7, name: "كونتر 2" },
      counters: [
        { id: 6, name: "كونتر بيدو", sort_order: 0, clinic_ids: [2] },
        { id: 7, name: "كونتر 2", sort_order: 1, clinic_ids: [5] },
      ],
      my_counter_id: 6,
    };
    server.use(
      http.get("/api/v1/schedule/", ({ request }) => {
        asked.push(new URL(request.url).searchParams.get("counter"));
        return HttpResponse.json(schedule);
      }),
    );
    renderApp("/appointments?counter=7");
    await loaded();
    // The URL is what the day view asks with: the counter the person pressed, not the one on their
    // shift (6) and not the default.
    expect(asked[0]).toBe("7");
    expect(await screen.findByRole("button", { name: "كونتر 2" })).toHaveAttribute("aria-pressed", "true");

    // Pressing كل العيادات says so in the URL too, and the view asks for the whole branch.
    await user().click(screen.getByRole("button", { name: "كل العيادات" }));
    await waitFor(() => expect(asked).toContain("all"));
  });

  it("a doctor sees the calendar but no booking controls and no waitlist add", async () => {
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: ["appointments.read", "appointments.complete"] })));
    renderApp("/appointments");
    await loaded();
    expect(screen.queryByRole("button", { name: "حجز موعد" })).toBeNull();
    expect(screen.queryByRole("button", { name: "إضافة لقائمة الانتظار" })).toBeNull();
  });
});

describe("bringing a clinic's column into view", () => {
  // Measured in a browser at 390: the grid's scrollport, the 52px time column pinned over its
  // inline start, and a 156px clinic column. The arithmetic is what was wrong - centring the
  // column left it half under the pinned time column - so the arithmetic is what is tested.
  const geometry = () => {
    const scroller = document.createElement("div");
    scroller.className = "cal__scroll";
    const gutter = document.createElement("div");
    gutter.className = "cal__gutter";
    const col = document.createElement("div");
    scroller.append(gutter, col);
    const rect = (left: number, right: number) =>
      ({ left, right, width: right - left, top: 0, bottom: 0, height: 0, x: left, y: 0, toJSON: () => ({}) }) as DOMRect;
    scroller.getBoundingClientRect = () => rect(13, 377);
    gutter.getBoundingClientRect = () => rect(325, 377);
    let left = 0;
    Object.defineProperty(scroller, "scrollLeft", {
      get: () => left,
      set: (v: number) => {
        left = v;
      },
      configurable: true,
    });
    return {
      scroller,
      col,
      place: (l: number, r: number) => {
        col.getBoundingClientRect = () => rect(l, r);
      },
      scrolled: () => left,
    };
  };
  const direction = (d: "rtl" | "ltr") =>
    vi.spyOn(window, "getComputedStyle").mockReturnValue({ direction: d } as CSSStyleDeclaration);
  afterEach(() => vi.restoreAllMocks());

  it("pulls a column that runs past the pinned time column back to it", () => {
    direction("rtl");
    const g = geometry();
    g.place(250, 406);
    scrollColumnIntoView(g.scroller, g.col);
    // 406 - (377 - 52 - 4) = 85
    expect(g.scrolled()).toBe(85);
  });

  it("leaves a column that is already readable where it is", () => {
    direction("rtl");
    const g = geometry();
    g.place(94, 250);
    scrollColumnIntoView(g.scroller, g.col);
    expect(g.scrolled()).toBe(0);
  });

  it("brings a column that sits past the far end back into the grid", () => {
    direction("rtl");
    const g = geometry();
    g.place(5, 161);
    scrollColumnIntoView(g.scroller, g.col);
    // 5 - (13 + 4) = -12
    expect(g.scrolled()).toBe(-12);
  });

  it("does the same in a left-to-right scroller", () => {
    direction("ltr");
    const g = geometry();
    g.place(400, 556);
    scrollColumnIntoView(g.scroller, g.col);
    // 400 - (13 + 52 + 4) = 331
    expect(g.scrolled()).toBe(331);
  });
});

it("keeps the keyboard inside the dialog, and the foot off the last field", async () => {
  renderApp("/appointments");
  await loaded();
  const u = user();
  await u.click(screen.getByRole("button", { name: "حجز موعد" }));
  const dlg = await screen.findByRole("dialog");
  // Focus starts inside the dialog, not on the page behind the scrim.
  expect(dlg.contains(document.activeElement)).toBe(true);
  const items = Array.from(dlg.querySelectorAll<HTMLElement>('button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'));
  const first = items[0];
  const last = items[items.length - 1];
  if (!first || !last) throw new Error("the dialog has no focusable control to cycle");
  last.focus();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true }));
  expect(document.activeElement).toBe(first);
  // And backwards from the first lands on the last.
  first.focus();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true }));
  expect(document.activeElement).toBe(last);
});
