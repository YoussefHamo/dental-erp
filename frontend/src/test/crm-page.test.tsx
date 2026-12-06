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
});
