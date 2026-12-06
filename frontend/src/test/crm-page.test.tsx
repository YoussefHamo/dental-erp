import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = {
  ...receptionMe,
  permissions: ["patients.read", "patients.write", "crm.callcentre"],
};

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
      http.get("/api/v1/crm/complaints/", () => HttpResponse.json({
        branch: { id: 1, code: "MI" }, results: [complaint],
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
