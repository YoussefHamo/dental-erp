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

  it("dates are dd/mm/yyyy", async () => {
    renderApp("/appointments");
    expect(await screen.findByText("07/12/2026")).toBeInTheDocument();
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
    await u.selectOptions(within(dlg).getByLabelText(/الوقت/), "14:00");
    await u.click(within(dlg).getByRole("button", { name: "حجز الميعاد" }));
    await waitFor(() => expect(body).toMatchObject({ doctor: 10, start: "2026-12-07T12:00:00.000Z", end: "2026-12-07T12:30:00.000Z" }));
  });

  it("a taken slot is explained and the person stays on the list", async () => {
    server.use(http.post("/api/v1/waitlist/1/promote/", () => authError("slot_taken", 409)));
    renderApp("/appointments");
    await loaded();
    const u = user();
    await u.click(screen.getByRole("button", { name: "حجز ميعاد منتظر 1" }));
    const dlg = await screen.findByRole("dialog");
    await u.click(within(dlg).getByRole("button", { name: "حجز الميعاد" }));
    expect(await within(dlg).findByRole("alert")).toHaveTextContent("محجوز بالفعل");
    expect(screen.getByTestId("waiting-count")).toHaveTextContent("3");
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

  it("a doctor sees the calendar but no booking controls and no waitlist add", async () => {
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: ["appointments.read", "appointments.complete"] })));
    renderApp("/appointments");
    await loaded();
    expect(screen.queryByRole("button", { name: "حجز موعد" })).toBeNull();
    expect(screen.queryByRole("button", { name: "إضافة لقائمة الانتظار" })).toBeNull();
  });
});
