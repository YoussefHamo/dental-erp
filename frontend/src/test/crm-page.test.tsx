import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = {
  ...receptionMe,
  permissions: ["patients.read", "patients.write", "crm.callcentre"],
};

/** The day's three counts. Stubbed for every test here, so no test has to know about the report
 *  unless it is reading it. */
const todaySummary = {
  date: "2026-12-06",
  branch: { id: 1, code: "MI" },
  contacts: [],
  bookings: { count: 0, call_centre: 0, moderation: 0 },
  open_complaints: 0,
};
beforeEach(() => {
  server.use(http.get("/api/v1/crm/today/", () => HttpResponse.json(todaySummary)));
});

const contact = {
  id: 5,
  branch: { id: 1, code: "MI" },
  patient: { id: 3, full_name: "نورهان سيد", file_number: "MI-000123", phone: "+201002748815" },
  channel: "call",
  direction: "in",
  outcome: "inquiry",
  note: "سألت عن تكلفة الحشو",
  appointment: null,
  complaint: null,
  created_by: { id: 1, full_name: "منى عبد الله" },
  created_at: "2026-12-06T08:30:00Z",
};

describe("the CRM log", () => {
  it("lists today's contacts with who logged them, and logs a new one", async () => {
    let sent: unknown;
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [contact],
      })),
      http.get("/api/v1/patients/", () => HttpResponse.json({
        results: [{ id: 3, full_name: "نورهان سيد", file_number: "MI-000123", phone: "+201002748815" }],
        next: null,
      })),
      http.post("/api/v1/crm/contacts/", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ ...contact, id: 6 }, { status: 201 });
      }),
    );
    renderApp("/crm");

    // Today's log: the contact, and the count beside the person who logged it.
    expect(await screen.findByText("نورهان سيد")).toBeInTheDocument();
    expect(screen.getByText(ar["crm.today"])).toBeInTheDocument();
    expect(screen.getAllByText("منى عبد الله").length).toBeGreaterThan(0);
    expect(screen.getByText("سألت عن تكلفة الحشو")).toBeInTheDocument();

    // Log a second call against the patient found by name.
    await userEvent.click(screen.getByRole("button", { name: ar["crm.log"] }));
    await userEvent.type(screen.getByLabelText(ar["crm.find_patient"]), "نورهان");
    await userEvent.click(await within(screen.getByRole("dialog")).findByText("MI-000123"));
    await userEvent.type(screen.getByLabelText(ar["crm.note"]), "اتصلت تتأكد من الميعاد");
    await userEvent.click(screen.getByRole("button", { name: ar["crm.save"] }));

    await waitFor(() =>
      expect(sent).toEqual({
        patient: 3,
        channel: "call",
        direction: "in",
        outcome: "inquiry",
        note: "اتصلت تتأكد من الميعاد",
        branch: 1,
        complaint: null,
      }),
    );
  });

  it("says a channel is not yours instead of hiding it", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/patients/", () =>
        HttpResponse.json({ results: [], next: null, previous: null, other_branches: [] })),
      http.post("/api/v1/patients/", () => HttpResponse.json({
        id: 9, full_name: "نورهان سيد", file_number: "MI-000999", phone: "+201002748815",
      }, { status: 201 })),
      http.post("/api/v1/crm/contacts/", () => HttpResponse.json(
        { error: { code: "crm_channel_not_allowed", message: "x", field_errors: {}, trace_id: "t" } },
        { status: 403 },
      )),
    );
    renderApp("/crm");
    expect(await screen.findByText(ar["crm.empty"])).toBeInTheDocument();

    // A caller nobody knows: created from name and phone on the same screen.
    await userEvent.click(screen.getByRole("button", { name: ar["crm.log"] }));
    await userEvent.type(screen.getByLabelText(ar["crm.find_patient"]), "01002748815");
    await userEvent.type(screen.getByLabelText(ar["crm.new_name"]), "نورهان سيد");
    await userEvent.type(screen.getByLabelText(ar["crm.new_phone"]), "01002748815");
    await userEvent.selectOptions(screen.getByLabelText(ar["crm.gender"]), "female");
    await userEvent.click(screen.getByRole("button", { name: ar["crm.create_patient"] }));
    await waitFor(() => expect(screen.getByRole("button", { name: ar["crm.save"] })).toBeEnabled());

    await userEvent.click(screen.getByRole("button", { name: ar["crm.save"] }));
    expect(await screen.findByRole("alert")).toHaveTextContent(ar["crm.err.channel"]);
  });

  const complaint = {
    id: 5,
    branch: { id: 1, code: "MI" },
    patient: { id: 3, full_name: "نورهان سيد", file_number: "MI-000123", phone: "+201002748815" },
    channel: "call",
    subject: "استنى كتير",
    status: "open",
    opened_by: { id: 1, full_name: "منى عبد الله" },
    handled_by: null,
    resolution: "",
    created_at: "2026-12-06T08:00:00Z",
    handled_at: null,
    closed_at: null,
  };
  const withComplaints = {
    ...me,
    permissions: [...me.permissions, "crm.complaint_manage"],
  };

  it("shows the branch's open complaints and takes a resolution", async () => {
    let handled: unknown;
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(withComplaints)),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/crm/complaints/", ({ request }) => HttpResponse.json({
        branch: { id: 1, code: "MI" },
        results: request.url.includes("status=handled") ? [] : [complaint],
      })),
      http.post("/api/v1/crm/complaints/5/handle/", async ({ request }) => {
        handled = await request.json();
        return HttpResponse.json({ ...complaint, status: "handled", resolution: "اتصلنا بيها" });
      }),
    );
    renderApp("/crm");
    expect(await screen.findByText(ar["crm.complaints"])).toBeInTheDocument();
    expect(await screen.findByText("استنى كتير")).toBeInTheDocument();
    expect(screen.getByText(ar["crm.opened_by"])).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: ar["crm.resolve"] }));
    await userEvent.type(screen.getByLabelText(ar["crm.resolve_hint"]), "اتصلنا بيها");
    await userEvent.click(screen.getByRole("button", { name: ar["crm.save"] }));
    await waitFor(() => expect(handled).toEqual({ resolution: "اتصلنا بيها" }));
  });

  it("raises the complaint first and then logs the call that raised it", async () => {
    const order: string[] = [];
    let logged: Record<string, unknown> = {};
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(withComplaints)),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/crm/complaints/", () => HttpResponse.json({
        branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/patients/", () => HttpResponse.json({
        results: [{ id: 3, full_name: "نورهان سيد", file_number: "MI-000123", phone: "+201002748815" }],
        next: null, previous: null, other_branches: [],
      })),
      http.post("/api/v1/crm/complaints/", async ({ request }) => {
        order.push("complaint");
        const body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...complaint, subject: body.subject as string }, { status: 201 });
      }),
      http.post("/api/v1/crm/contacts/", async ({ request }) => {
        order.push("contact");
        logged = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...contact, id: 7, outcome: "complaint" }, { status: 201 });
      }),
    );
    renderApp("/crm");
    await userEvent.click(await screen.findByRole("button", { name: ar["crm.log"] }));
    await userEvent.type(screen.getByLabelText(ar["crm.find_patient"]), "نورهان");
    await userEvent.click(await within(screen.getByRole("dialog")).findByText("MI-000123"));
    await userEvent.selectOptions(screen.getByLabelText(ar["crm.outcome"]), "complaint");
    await userEvent.type(screen.getByLabelText(ar["crm.subject"]), "الانتظار طويل");
    await userEvent.click(screen.getByRole("button", { name: ar["crm.save"] }));

    await waitFor(() => expect(order).toEqual(["complaint", "contact"]));
    expect(logged.outcome).toBe("complaint");
    expect(logged.complaint).toBe(5);
  });
});

describe("the report", () => {
  it("is the day's contacts per person per channel, the CRM bookings, and the open complaints", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () =>
        HttpResponse.json({ ...me, permissions: [...me.permissions, "crm.complaint_manage"] })),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/crm/complaints/", () => HttpResponse.json({
        branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/crm/today/", () => HttpResponse.json({
        ...todaySummary,
        contacts: [
          { staff: { id: 1, full_name: "منى عبد الله" }, channel: "call", count: 3 },
          { staff: { id: 1, full_name: "منى عبد الله" }, channel: "whatsapp", count: 1 },
        ],
        bookings: { count: 3, call_centre: 2, moderation: 1 },
        open_complaints: 4,
      })),
    );
    renderApp("/crm");

    // One line per person, the channels on it; then the three counts on their own lines.
    const card = (await screen.findByText(ar["crm.today"])).closest(".crm-today") as HTMLElement;
    expect(within(card).getByText("منى عبد الله")).toBeInTheDocument();
    expect(within(card).getByText(/مكالمة 3/)).toBeInTheDocument();
    expect(within(card).getByText(/واتساب 1/)).toBeInTheDocument();
    expect(within(card).getByText(ar["crm.report.call_centre"]).nextSibling).toHaveTextContent("2");
    expect(within(card).getByText(ar["crm.report.moderation"]).nextSibling).toHaveTextContent("1");
    expect(within(card).getByText(ar["crm.report.open_complaints"]).nextSibling).toHaveTextContent("4");
  });
});

describe("booking from a contact", () => {
  it("opens the normal booking dialog and stamps where it came from, then logs the contact", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-06T09:00:00Z") });
    let booked: Record<string, unknown> = {};
    let logged: Record<string, unknown> = {};
    const schedule = {
      date: "2026-12-06", branch: { id: 1, code: "MI" },
      hours: { open: "09:00", close: "17:00", is_default: false },
      durations: [30],
      doctors: [{ id: 10, full_name: "د. أحمد سمير", hours: { start: "09:00", end: "17:00", break_start: null, break_end: null, clinic_number: 1 } }],
      appointments: [], waiting_count: 0, waiting: [],
    };
    server.use(
      http.get("/api/v1/auth/me/", () =>
        HttpResponse.json({ ...me, permissions: [...me.permissions, "appointments.write"] })),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/schedule/", () => HttpResponse.json(schedule)),
      http.get("/api/v1/patients/", () => HttpResponse.json({
        results: [{ id: 3, full_name: "نورهان سيد", file_number: "MI-000123", branch: { id: 1, code: "MI" }, phone: "+201002748815", age: null, gender: "female", company_name: null }],
        next: null, previous: null, other_branches: [],
      })),
      http.post("/api/v1/appointments/", async ({ request }) => {
        booked = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({
          id: 77, status: "booked", reason: "", notes: "",
          patient: { id: 3, full_name: "نورهان سيد", file_number: "MI-000123", phone: "+201002748815" },
          doctor: { id: 10, full_name: "د. أحمد سمير" }, branch: { id: 1, code: "MI" },
          start: "2026-12-06T09:00:00Z", end: "2026-12-06T09:30:00Z",
        }, { status: 201 });
      }),
      http.post("/api/v1/crm/contacts/", async ({ request }) => {
        logged = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...contact, id: 8, outcome: "booking", appointment: 77 }, { status: 201 });
      }),
    );
    const u = userEvent.setup({ advanceTimers: () => undefined });
    renderApp("/crm");

    await u.click(await screen.findByRole("button", { name: ar["crm.log"] }));
    await u.type(screen.getByLabelText(ar["crm.find_patient"]), "نورهان");
    await u.click(await within(screen.getByRole("dialog")).findByText("MI-000123"));
    await u.click(screen.getByRole("button", { name: ar["crm.book"] }));

    // The booking screen's own dialog, with the patient already on it: no second flow, no retyping.
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText(/MI-000123/)).toBeInTheDocument();
    const chip = dlg.querySelector(".slot-picker button") as HTMLButtonElement;
    await u.click(chip);
    await u.click(within(dlg).getByRole("button", { name: ar["booking.save"] }));

    await waitFor(() => expect(booked.source).toBe("call_centre"));
    expect(booked.patient).toBe(3);
    await waitFor(() => expect(logged.outcome).toBe("booking"));
    expect(logged.appointment).toBe(77);
    vi.useRealTimers();
  });
});

const handledComplaint = {
  id: 9,
  branch: { id: 1, code: "MI" },
  patient: { id: 3, full_name: "نورهان سيد", file_number: "MI-000123", phone: "+201002748815" },
  channel: "call",
  subject: "استنى كتير",
  status: "handled",
  opened_by: { id: 1, full_name: "منى عبد الله" },
  handled_by: { id: 1, full_name: "منى عبد الله" },
  resolution: "اتصلنا بيها",
  created_at: "2026-12-06T08:00:00Z",
  handled_at: "2026-12-06T09:00:00Z",
  closed_at: null,
};

const signedIn = (perms: string[]) =>
  http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: perms }));

describe("the queue's other two states", () => {
  it("closes a complaint that has been handled", async () => {
    let closed: number | null = null;
    server.use(
      signedIn([...me.permissions, "crm.complaint_manage"]),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/crm/complaints/", ({ request }) => HttpResponse.json({
        branch: { id: 1, code: "MI" },
        results: request.url.includes("status=handled") ? [handledComplaint] : [],
      })),
      http.post("/api/v1/crm/complaints/9/close/", () => {
        closed = 9;
        return HttpResponse.json({ ...handledComplaint, status: "closed", closed_at: "2026-12-06T10:00:00Z" });
      }),
    );
    renderApp("/crm");
    expect(await screen.findByText(ar["crm.handled"])).toBeInTheDocument();
    expect(screen.getByText("اتصلنا بيها")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: ar["crm.close"] }));
    await waitFor(() => expect(closed).toBe(9));
  });

  it("puts the CRM in the rail for someone who only handles complaints", async () => {
    server.use(
      signedIn(["patients.read", "crm.complaint_manage"]),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/crm/complaints/", () => HttpResponse.json({
        branch: { id: 1, code: "MI" }, results: [],
      })),
    );
    renderApp("/crm");
    expect(await screen.findByRole("link", { name: ar["nav.crm"] })).toBeInTheDocument();
    expect(await screen.findByText(ar["crm.complaints"])).toBeInTheDocument();
  });
});

describe("a caller who is already on a file", () => {
  it("will not register them without a gender", async () => {
    server.use(
      signedIn(me.permissions),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/patients/", () =>
        HttpResponse.json({ results: [], next: null, previous: null, other_branches: [] })),
    );
    renderApp("/crm");
    await userEvent.click(await screen.findByRole("button", { name: ar["crm.log"] }));
    await userEvent.type(screen.getByLabelText(ar["crm.find_patient"]), "01112223333");
    await userEvent.type(screen.getByLabelText(ar["crm.new_name"]), "سامي فؤاد");
    await userEvent.type(screen.getByLabelText(ar["crm.new_phone"]), "01112223333");
    const create = screen.getByRole("button", { name: ar["crm.create_patient"] });
    expect(create).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText(ar["crm.gender"]), "male");
    expect(create).toBeEnabled();
  });

  it("takes the file the server already matched instead of showing an error", async () => {
    const existing = {
      id: 7, file_number: "MI-000007", full_name: "سامي فؤاد", branch: { id: 1, code: "MI" },
      phone: "+201112223333", age: 41, gender: "male", company_name: null,
    };
    server.use(
      signedIn(me.permissions),
      http.get("/api/v1/crm/contacts/", () => HttpResponse.json({
        date: "2026-12-06", branch: { id: 1, code: "MI" }, results: [],
      })),
      http.get("/api/v1/patients/", () =>
        HttpResponse.json({ results: [], next: null, previous: null, other_branches: [] })),
      http.post("/api/v1/patients/", () => HttpResponse.json({
        error: {
          code: "duplicate_patient", message: "dup", field_errors: {}, trace_id: "t",
          details: {
            matches: [{ id: 7, file_number: "MI-000007", full_name: "سامي فؤاد", phone: "+201112223333", branch: "MI", matched_on: ["phone"] }],
            found_in_other_branches: [], can_override: true,
          },
        },
      }, { status: 409 })),
      http.get("/api/v1/patients/7/", () => HttpResponse.json({ ...existing, phone_raw: "01112223333" })),
    );
    renderApp("/crm");
    await userEvent.click(await screen.findByRole("button", { name: ar["crm.log"] }));
    await userEvent.type(screen.getByLabelText(ar["crm.find_patient"]), "سامي فؤاد");
    await userEvent.type(screen.getByLabelText(ar["crm.new_name"]), "سامي فؤاد");
    await userEvent.type(screen.getByLabelText(ar["crm.new_phone"]), "01112223333");
    await userEvent.selectOptions(screen.getByLabelText(ar["crm.gender"]), "male");
    await userEvent.click(screen.getByRole("button", { name: ar["crm.create_patient"] }));

    const take = await screen.findByRole("button", { name: new RegExp(ar["crm.dup.use"]) });
    await userEvent.click(take);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: ar["crm.save"] })).toBeEnabled());
    const field = screen.getByLabelText(ar["crm.find_patient"]) as HTMLInputElement;
    expect(field.value).toContain("MI-000007");
  });
});
