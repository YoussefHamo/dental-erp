import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { Patient } from "../features/patients/types";
import { normalizePhone, parseNationalId } from "../features/patients/validation";
import { ar } from "../i18n/ar";
import { authError, http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = { ...receptionMe, permissions: ["patients.read", "patients.write", "branches.read"] };
const signedIn = () => http.get("/api/v1/auth/me/", () => HttpResponse.json(me));

const patient: Patient = {
  id: 7, file_number: "MI-000007", full_name: "نورهان سيد عبد الحميد", branch: { id: 1, code: "MI" },
  phone: "+201002748815", phone_raw: "0100 274 8815", phone2: "", phone2_raw: "", age: 34, gender: "female",
  national_id: null, birth_date: "1992-11-02", has_medical_alerts: false, can_read_medical: true, address: "", source: "", family_of: null,
  payer_type: "cash", company: null, medical_card_number: "", coverage_percent: "100.00", company_name: null,
  allergies: "بنسلين", chronic_conditions: "سكري نوع 2، ارتفاع ضغط", current_medication: "ميتفورمين",
  is_pregnant: null, is_smoker: false, medical_notes: "", notes: "",
  created_at: "2026-12-04T07:00:00Z", updated_at: "2026-12-04T07:00:00Z",
};

describe("validation helpers", () => {
  it("normalises every way of writing one mobile", () => {
    for (const raw of ["01002748815", "0100 274 8815", "+201002748815", "٠١٠٠٢٧٤٨٨١٥"]) {
      expect(normalizePhone(raw)).toBe("+201002748815");
    }
    expect(normalizePhone("12345")).toBeNull();
    expect(normalizePhone("+441002748815")).toBeNull();
  });
  it("reads birth date and gender from a national id and rejects a bad one", () => {
    expect(parseNationalId("29211020200023")).toEqual({ birthDate: "1992-11-02", gender: "female" });
    expect(parseNationalId("29213020200023")).toBeNull();
    expect(parseNationalId("123")).toBeNull();
  });
});

describe("patient search", () => {
  it("lists results and shows the other-branch hint without a name", async () => {
    server.use(signedIn(), http.get("/api/v1/patients/", ({ request }) => {
      const q = new URL(request.url).searchParams.get("q");
      return HttpResponse.json({
        results: q ? [] : [{ id: 7, file_number: "MI-000007", full_name: patient.full_name, branch: patient.branch, phone: patient.phone, age: 34, gender: "female" }],
        next: null, previous: null, other_branches: q ? ["SM"] : [],
      });
    }));
    renderApp("/patients");
    expect(await screen.findByRole("link", { name: patient.full_name })).toHaveAttribute("href", "/patients/7");
    await userEvent.type(screen.getByLabelText(ar["patients.search_label"]), "01099998888");
    expect(await screen.findByText(/\(SM\)/)).toBeInTheDocument();
  });
});

describe("new patient form", () => {
  it("shows field errors from the schema and does not call the API", async () => {
    let called = false;
    server.use(signedIn(), http.post("/api/v1/patients/", () => { called = true; return HttpResponse.json(patient, { status: 201 }); }));
    renderApp("/patients/new");
    await userEvent.type(await screen.findByLabelText(new RegExp(ar["patients.field.full_name"])), "نورهان");
    await userEvent.type(screen.getByLabelText(new RegExp("^" + ar["patients.field.phone"])), "12345");
    await userEvent.click(screen.getByRole("button", { name: ar["patients.create"] }));
    expect(await screen.findByText(ar["patients.err.name"])).toBeInTheDocument();
    expect(screen.getByText(ar["patients.err.phone"])).toBeInTheDocument();
    expect(screen.getByText(ar["patients.err.required"])).toBeInTheDocument(); // gender
    expect(called).toBe(false);
  });

  it("rejects a national id that contradicts the gender", async () => {
    server.use(signedIn());
    renderApp("/patients/new");
    await userEvent.type(await screen.findByLabelText(new RegExp(ar["patients.field.full_name"])), "كريم سيد عبد الحميد");
    await userEvent.type(screen.getByLabelText(new RegExp("^" + ar["patients.field.phone"])), "01112223334");
    await userEvent.selectOptions(screen.getByLabelText(new RegExp(ar["patients.field.gender"])), "male");
    await userEvent.type(screen.getByLabelText(ar["patients.field.national_id"]), "29211020200023");
    await userEvent.click(screen.getByRole("button", { name: ar["patients.create"] }));
    expect(await screen.findByText(ar["patients.err.nid_gender"])).toBeInTheDocument();
  });

  it("surfaces the duplicate warning and creates a family-linked file on request", async () => {
    const bodies: Record<string, unknown>[] = [];
    let fileGets = 0;
    server.use(signedIn(), http.post("/api/v1/patients/", async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      bodies.push(body);
      if (!body.family_of) {
        return HttpResponse.json({ error: { code: "duplicate_patient", message: "dup", field_errors: {}, trace_id: "t", details: {
          matches: [{ id: 7, file_number: "MI-000007", full_name: patient.full_name, phone: patient.phone, branch: "MI", matched_on: ["phone"] }],
          found_in_other_branches: [], can_override: true } } }, { status: 409 });
      }
      return HttpResponse.json({ ...patient, id: 8, file_number: "MI-000008", family_of: 7 }, { status: 201 });
    }), http.get("/api/v1/patients/8/", () => {
      fileGets += 1;
      return HttpResponse.json({ ...patient, id: 8, file_number: "MI-000008", family_of: 7 });
    }));
    renderApp("/patients/new");
    await userEvent.type(await screen.findByLabelText(new RegExp(ar["patients.field.full_name"])), "كريم سيد عبد الحميد");
    await userEvent.type(screen.getByLabelText(new RegExp("^" + ar["patients.field.phone"])), "0100 274 8815");
    await userEvent.selectOptions(screen.getByLabelText(new RegExp(ar["patients.field.gender"])), "male");
    await userEvent.click(screen.getByRole("button", { name: ar["patients.create"] }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(ar["patients.dup.title_phone"]);
    expect(within(alert).getByRole("link", { name: ar["patients.dup.open"] })).toHaveAttribute("href", "/patients/7");
    await userEvent.click(within(alert).getByRole("button", { name: ar["patients.dup.family"] }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]).toMatchObject({ family_of: 7, branch: 1 });
    expect(await screen.findByText("MI-000008")).toBeInTheDocument();
    await waitFor(() => expect(fileGets).toBeGreaterThanOrEqual(1));
  });

  it("does not offer an override for a duplicate national id", async () => {
    server.use(signedIn(), http.post("/api/v1/patients/", () =>
      HttpResponse.json({ error: { code: "duplicate_patient", message: "dup", field_errors: {}, trace_id: "t", details: {
        matches: [{ id: 7, file_number: "MI-000007", full_name: patient.full_name, phone: patient.phone, branch: "MI", matched_on: ["national_id"] }],
        found_in_other_branches: [], can_override: false } } }, { status: 409 })));
    renderApp("/patients/new");
    await userEvent.type(await screen.findByLabelText(new RegExp(ar["patients.field.full_name"])), "نورهان سيد عبد الحميد");
    await userEvent.type(screen.getByLabelText(new RegExp("^" + ar["patients.field.phone"])), "01002748815");
    await userEvent.selectOptions(screen.getByLabelText(new RegExp(ar["patients.field.gender"])), "female");
    await userEvent.click(screen.getByRole("button", { name: ar["patients.create"] }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(ar["patients.dup.title"]);
    expect(within(alert).queryByRole("button", { name: ar["patients.dup.family"] })).toBeNull();
    expect(alert).toHaveTextContent(ar["patients.dup.id_note"]);
  });
});

describe("patient file", () => {
  it("shows the header, all 11 tabs and honest empty states", async () => {
    server.use(
      signedIn(),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/xrays/", () =>
        HttpResponse.json({ results: [], next: null, previous: null }),
      ),
    );
    renderApp("/patients/7");
    expect(await screen.findByText("MI-000007")).toBeInTheDocument();
    expect(screen.getAllByRole("tab")).toHaveLength(11);
    await userEvent.click(screen.getByRole("tab", { name: ar["patients.tab.xray"] }));
    expect(await screen.findByText(ar["patients.xray.empty"])).toBeInTheDocument();
  });

  it("saves only the changed demographic field and maps a server field error", async () => {
    const bodies: Record<string, unknown>[] = [];
    server.use(signedIn(), http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.patch("/api/v1/patients/7/", async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>);
        return bodies.length === 1
          ? authError("validation_error", 400, { phone_raw: ["Not a valid Egyptian mobile number."] })
          : HttpResponse.json({ ...patient, address: "الإسكندرية", updated_at: "2026-12-04T08:00:00Z" });
      }));
    renderApp("/patients/7");
    const address = await screen.findByLabelText(ar["patients.field.address"]);
    await userEvent.type(address, "الإسكندرية");
    await userEvent.click(screen.getByRole("button", { name: ar["common.save"] }));
    expect(await screen.findByText("Not a valid Egyptian mobile number.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: ar["common.save"] }));
    expect(await screen.findByText(ar["common.saved"])).toBeInTheDocument();
    expect(bodies[0]).toEqual({ address: "الإسكندرية" });
  });

  it("shows the medical history and saves an edit", async () => {
    let sent: Record<string, unknown> = {};
    server.use(signedIn(), http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.patch("/api/v1/patients/7/", async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...patient, allergies: "لاتكس" });
      }));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.medical"] }));
    expect(screen.getByText("بنسلين")).toBeInTheDocument();
    expect(screen.getByText("سكري نوع 2")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: ar["common.edit"] }));
    const field = screen.getByLabelText(ar["patients.field.allergies"]);
    await userEvent.clear(field);
    await userEvent.type(field, "لاتكس");
    await userEvent.click(screen.getByRole("button", { name: ar["common.save"] }));
    await waitFor(() => expect(sent).toMatchObject({ allergies: "لاتكس", is_smoker: false }));
    expect(await screen.findByText("لاتكس")).toBeInTheDocument();
  });

  it("answers 404 with a plain not-found message", async () => {
    server.use(signedIn(), http.get("/api/v1/patients/99/", () => authError("not_found", 404)));
    renderApp("/patients/99");
    expect(await screen.findByText(ar["patients.not_found"])).toBeInTheDocument();
  });
});

describe("patient file: appointments and invoices tabs", () => {
  const perms = ["patients.read", "patients.write", "branches.read", "appointments.read", "invoices.read"];
  const meAll = { ...receptionMe, permissions: perms };
  const appt = (id: number, start: string, status: string) => ({
    id, patient: { id: 7, full_name: patient.full_name, file_number: "MI-000007", phone: patient.phone },
    doctor: { id: 4, full_name: "د. أحمد سمير" }, branch: { id: 1, code: "MI" },
    start, end: start.replace("T10:00", "T10:30"), reason: "كشف", status, notes: "",
  });

  it("lists this patient's visits with Cairo time and the status word", async () => {
    server.use(http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })), http.get("/api/v1/auth/me/", () => HttpResponse.json(meAll)), http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/appointments/", () => HttpResponse.json({ count: 2, limit: 200, results: [appt(2, "2026-12-07T10:00:00+02:00", "booked"), appt(1, "2026-11-01T10:00:00+02:00", "done")] })));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.appts"] }));
    expect(await screen.findByText("7 ديسمبر 2026")).toBeInTheDocument();
    expect(screen.getByText("1 نوفمبر 2026")).toBeInTheDocument();
    expect(screen.getAllByText("10:00 AM - 10:30 AM")).toHaveLength(2);
    expect(screen.getByText(ar["status.done"])).toBeInTheDocument();
  });

  it("shows the branch of each visit for an owner working across branches", async () => {
    const ownerMe = { ...meAll, role: { ...meAll.role, all_branches: true } };
    server.use(http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })), http.get("/api/v1/auth/me/", () => HttpResponse.json(ownerMe)), http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/appointments/", () => HttpResponse.json({ count: 1, limit: 200, results: [appt(1, "2026-11-01T10:00:00+02:00", "done")] })));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.appts"] }));
    expect(await screen.findByRole("columnheader", { name: ar["pt.appts.branch"] })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "MI" })).toBeInTheDocument();
  });

  it("hides the branch column for a single-branch user", async () => {
    server.use(http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })), http.get("/api/v1/auth/me/", () => HttpResponse.json(meAll)), http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/appointments/", () => HttpResponse.json({ count: 1, limit: 200, results: [appt(1, "2026-11-01T10:00:00+02:00", "done")] })));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.appts"] }));
    expect(await screen.findByText("1 نوفمبر 2026")).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: ar["pt.appts.branch"] })).not.toBeInTheDocument();
  });

  it("says plainly when the history is longer than the page", async () => {
    server.use(http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })), http.get("/api/v1/auth/me/", () => HttpResponse.json(meAll)), http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/appointments/", () => HttpResponse.json({ count: 250, limit: 200, results: [appt(1, "2026-11-01T10:00:00+02:00", "done")] })));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.appts"] }));
    expect(await screen.findByText(/250/)).toBeInTheDocument();
  });

  it("shows the patient's invoices, the balance and a company name; denied without the permission", async () => {
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json(meAll)), http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "440.00" })),
      http.get("/api/v1/shifts/current/", () => HttpResponse.json(null)),
      http.get("/api/v1/invoices/", ({ request }) => {
        expect(new URL(request.url).searchParams.get("patient")).toBe("7");
        return HttpResponse.json([{ id: 2, number: "INV-MI-000002", status: "issued", paid_state: "unpaid", invoice_date: "2026-12-04", branch: { id: 1, code: "MI" },
          patient: { id: 7, full_name: patient.full_name, file_number: "MI-000007" }, doctor: { id: 4, full_name: "د. أحمد سمير" }, total: "440.00", paid: "0.00", remaining: "440.00",
          payer_type: "corporate", company: { id: 3, name: "شركة النيل" } }]);
      }));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.money"] }));
    expect(await screen.findByRole("link", { name: "INV-MI-000002" })).toHaveAttribute("href", "/invoices/2");
    expect(screen.getByText(/شركة النيل/)).toBeInTheDocument();
    expect((await screen.findAllByTestId("patient-balance")).every((b) => b.textContent?.includes("440"))).toBe(true);
  });
  it("collects a payment on the row without leaving the patient's file", async () => {
    let sent: Record<string, unknown> | null = null;
    const row = { id: 2, number: "INV-MI-000002", status: "issued", paid_state: "unpaid", invoice_date: "2026-12-04",
      branch: { id: 1, code: "MI" }, patient: { id: 7, full_name: patient.full_name, file_number: "MI-000007" },
      doctor: { id: 4, full_name: "د. أحمد سمير" }, total: "440.00", paid: "0.00", remaining: "440.00",
      payer_type: "corporate", company: { id: 3, name: "شركة النيل" } };
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, permissions: ["patients.read", "invoices.read", "payments.take", "branches.read"] })),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "440.00" })),
      http.get("/api/v1/shifts/current/", () => HttpResponse.json({ id: 5, is_open: true })),
      http.get("/api/v1/invoices/", () => HttpResponse.json([row])),
      http.post("/api/v1/invoices/2/payments/", async ({ request }) => { sent = (await request.json()) as Record<string, unknown>; return HttpResponse.json(row); }),
      // The receipt failing to load must not close the dialog or hide the money that was taken.
      http.get("/api/v1/invoices/2/receipt/", () => HttpResponse.json({ error: { code: "x", message: "x", field_errors: {}, trace_id: "t", details: {} } }, { status: 400 })));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.money"] }));
    await userEvent.click(await screen.findByRole("button", { name: ar["bill.collect"] }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.type(within(dlg).getByLabelText(ar["bill.amount_now"]), "440");
    await userEvent.click(within(dlg).getByRole("button", { name: ar["bill.collect"] }));
    await waitFor(() => expect(sent).not.toBeNull());
    expect((sent as unknown as Record<string, unknown>).amount).toBe("440.00");
    expect((sent as unknown as Record<string, unknown>).method).toBe("cash");
    // Reception is not sent to another screen: the file is still behind the dialog.
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "INV-MI-000002" })).toBeInTheDocument();
  });

  it("refuses an amount over what is left, once, and sends nothing", async () => {
    // The reviewer's point: delete the over-remaining rule from the shared money step and the
    // patient's tests stayed green, because the rule was only guarded on the invoice page. This is
    // the dialog's own wiring, and it fails when that rule goes.
    let sent = 0;
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, permissions: ["patients.read", "invoices.read", "payments.take", "branches.read"] })),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "440.00" })),
      http.get("/api/v1/shifts/current/", () => HttpResponse.json({ id: 5, is_open: true })),
      http.get("/api/v1/invoices/", () => HttpResponse.json([{ id: 2, number: "INV-MI-000002", status: "issued", paid_state: "unpaid", invoice_date: "2026-12-04",
        branch: { id: 1, code: "MI" }, patient: { id: 7, full_name: patient.full_name, file_number: "MI-000007" },
        doctor: { id: 4, full_name: "د. أحمد سمير" }, total: "440.00", paid: "0.00", remaining: "440.00",
        payer_type: "corporate", company: null }])),
      http.post("/api/v1/invoices/2/payments/", () => { sent += 1; return HttpResponse.json({}); }));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.money"] }));
    await userEvent.click(await screen.findByRole("button", { name: ar["bill.collect"] }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.type(within(dlg).getByLabelText(ar["bill.amount_now"]), "500");
    await userEvent.click(within(dlg).getByRole("button", { name: ar["bill.collect"] }));
    await waitFor(() => expect(within(dlg).getAllByText(ar["bill.err.over_remaining"])).toHaveLength(1));
    expect(sent).toBe(0);
  });

  it("refuses a card payment with no reference, and sends nothing", async () => {
    // The second half of the shared rule: anything but cash carries its reference. Same test shape,
    // so removing that check from moneyError turns this red.
    let sent = 0;
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, permissions: ["patients.read", "invoices.read", "payments.take", "branches.read"] })),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "440.00" })),
      http.get("/api/v1/shifts/current/", () => HttpResponse.json({ id: 5, is_open: true })),
      http.get("/api/v1/invoices/", () => HttpResponse.json([{ id: 2, number: "INV-MI-000002", status: "issued", paid_state: "unpaid", invoice_date: "2026-12-04",
        branch: { id: 1, code: "MI" }, patient: { id: 7, full_name: patient.full_name, file_number: "MI-000007" },
        doctor: { id: 4, full_name: "د. أحمد سمير" }, total: "440.00", paid: "0.00", remaining: "440.00",
        payer_type: "corporate", company: null }])),
      http.post("/api/v1/invoices/2/payments/", () => { sent += 1; return HttpResponse.json({}); }));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.money"] }));
    await userEvent.click(await screen.findByRole("button", { name: ar["bill.collect"] }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(within(dlg).getByRole("radio", { name: new RegExp(ar["bill.method.card"]) }));
    await userEvent.type(within(dlg).getByLabelText(ar["bill.amount_now"]), "100");
    await userEvent.click(within(dlg).getByRole("button", { name: ar["bill.collect"] }));
    expect(await within(dlg).findByText(ar["bill.err.invalid"])).toBeInTheDocument();
    expect(sent).toBe(0);
  });

  it("disables the row's collect action and says why when the drawer is closed", async () => {
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, permissions: ["patients.read", "invoices.read", "payments.take", "branches.read"] })),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "440.00" })),
      http.get("/api/v1/shifts/current/", () => HttpResponse.json(null)),
      http.get("/api/v1/invoices/", () => HttpResponse.json([{ id: 2, number: "INV-MI-000002", status: "issued", paid_state: "unpaid", invoice_date: "2026-12-04",
        branch: { id: 1, code: "MI" }, patient: { id: 7, full_name: patient.full_name, file_number: "MI-000007" },
        doctor: { id: 4, full_name: "د. أحمد سمير" }, total: "440.00", paid: "0.00", remaining: "440.00",
        payer_type: "corporate", company: null }])));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.money"] }));
    const action = await screen.findByRole("button", { name: ar["bill.collect"] });
    expect(action).toBeDisabled();
    expect(screen.getByText(ar["bill.shift_needed"])).toBeInTheDocument();
  });

  it("denies the invoices tab without invoices.read and never calls the API", async () => {
    let called = false;
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...meAll, permissions: ["patients.read", "branches.read"] })), http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/invoices/", () => { called = true; return HttpResponse.json([]); }));
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.money"] }));
    expect(await screen.findByText(ar["pt.money.denied"])).toBeInTheDocument();
    expect(called).toBe(false);
  });
});

describe("other-branch duplicates name a branch only when the API gives one", () => {
  async function submitDuplicate(branch: string) {
    server.use(signedIn(), http.post("/api/v1/patients/", () =>
      HttpResponse.json({ error: { code: "duplicate_patient", message: "dup", field_errors: {}, trace_id: "t", details: {
        matches: [], found_in_other_branches: [{ branch, matched_on: ["phone"] }], can_override: true } } }, { status: 409 })));
    renderApp("/patients/new");
    await userEvent.type(await screen.findByLabelText(new RegExp(ar["patients.field.full_name"])), "كريم سيد عبد الحميد");
    await userEvent.type(screen.getByLabelText(new RegExp("^" + ar["patients.field.phone"])), "01002748815");
    await userEvent.selectOptions(screen.getByLabelText(new RegExp(ar["patients.field.gender"])), "male");
    await userEvent.click(screen.getByRole("button", { name: ar["patients.create"] }));
    return screen.findByRole("alert");
  }

  it("reads a sentence with no branch for a scoped user", async () => {
    const alert = await submitDuplicate("");
    expect(alert).toHaveTextContent(ar["patients.dup.other_branch_unnamed"]);
    expect(alert).not.toHaveTextContent("undefined");
  });

  it("keeps the branch code when the API names it", async () => {
    const alert = await submitDuplicate("SM");
    expect(alert).toHaveTextContent(ar["patients.dup.other_branch"].replace("%s", "SM"));
  });

  it("search hint has no branch when the API sends an empty code", async () => {
    server.use(signedIn(), http.get("/api/v1/patients/", ({ request }) => {
      const q = new URL(request.url).searchParams.get("q");
      return HttpResponse.json({ results: [], next: null, previous: null, other_branches: q ? [""] : [] });
    }));
    renderApp("/patients");
    await userEvent.type(await screen.findByLabelText(ar["patients.search_label"]), "01099998888");
    expect(await screen.findByText(ar["patients.other_branch_unnamed"])).toBeInTheDocument();
  });
});
