import { screen, waitFor, within } from "@testing-library/react";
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
    expect(await within(dlg).findByRole("alert")).toHaveTextContent("محجوز بالفعل");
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
