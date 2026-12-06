import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { Patient } from "../features/patients/types";
import { ar } from "../i18n/ar";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const patient: Patient = {
  id: 7, file_number: "MI-000007", full_name: "نورهان سيد عبد الحميد", branch: { id: 1, code: "MI" },
  phone: "+201002748815", phone_raw: "0100 274 8815", phone2: "", phone2_raw: "", age: 34, gender: "female",
  national_id: null, birth_date: "1992-11-02", has_medical_alerts: false, can_read_medical: true, address: "", source: "", family_of: null,
  payer_type: "cash", company: null, medical_card_number: "", coverage_percent: "100.00", company_name: null,
  allergies: "", chronic_conditions: "", current_medication: "", is_pregnant: null, is_smoker: false,
  medical_notes: "", notes: "", created_at: "2026-12-04T07:00:00Z", updated_at: "2026-12-04T07:00:00Z",
};

const me = {
  ...receptionMe,
  permissions: ["patients.read", "branches.read", "invoices.read", "invoices.write"],
};

const entry = (id: number, tooth: string, name: string, share: string) => ({
  id, tooth, dentition: "permanent", procedure_type: "composite1", name_ar: name,
  completed_at: "2026-12-04T09:00:00Z", gross: share, company_share: "0.00", patient_share: share,
});

const invoice = {
  id: 9, number: null, status: "draft", paid_state: "unpaid", invoice_date: "2026-12-04",
  branch: { id: 1, code: "MI" }, patient: { id: 7, full_name: patient.full_name, file_number: "MI-000007" },
  doctor: { id: 4, full_name: "د. أحمد سمير" }, total: "4050.00", paid: "0.00", remaining: "4050.00",
  payer_type: "cash", company: null, appointment: null, shift: 5, notes: "", discount_reason: "",
  void_reason: "", issued_at: null, lines: [], gross: "4050.00", discount: "0.00", invoice_discount: "0.00",
  payments: [], installments: null, patient_balance: "4050.00", medical_card_number: "", refund_requests: [], pending_refund: null,
};

const base = [
  http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
  http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
  http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "4050.00" })),
  http.get("/api/v1/invoices/", () => HttpResponse.json([])),
];

async function openMoney() {
  renderApp("/patients/7");
  await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.money"] }));
}

describe("money from the chart", () => {
  it("bills the selected completed procedures into one invoice", async () => {
    let sent: unknown;
    server.use(
      ...base,
      http.get("/api/v1/patients/7/billable/", () =>
        HttpResponse.json([entry(1, "16", "كمبوزيت كلاس 1", "850.00"), entry(2, "36", "تاج", "3200.00")]),
      ),
      http.get("/api/v1/advances/", () => HttpResponse.json([])),
      http.post("/api/v1/invoices/from-completed/", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(invoice, { status: 201 });
      }),
      http.get("/api/v1/invoices/9/", () => HttpResponse.json(invoice)),
      http.get("/api/v1/shifts/current/", () => HttpResponse.json(null)),
      http.get("/api/v1/schedule/", () =>
        HttpResponse.json({ date: "2026-12-04", branch: { id: 1, code: "MI" }, doctors: [], appointments: [], waitlist: [] }),
      ),
    );
    await openMoney();
    await userEvent.click(await screen.findByLabelText("كمبوزيت كلاس 1 16"));
    await userEvent.click(screen.getByLabelText("تاج 36"));
    expect(screen.getByTestId("billable-total")).toHaveTextContent("4,050.00");
    await userEvent.click(screen.getByRole("button", { name: ar["pt.money.billable_action"] }));
    await waitFor(() => expect(sent).toEqual({ patient: 7, entries: [1, 2], notes: "" }));
  });

  it("says why a procedure could not be billed", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/billable/", () => HttpResponse.json([entry(1, "16", "كمبوزيت كلاس 1", "850.00")])),
      http.get("/api/v1/advances/", () => HttpResponse.json([])),
      http.post("/api/v1/invoices/from-completed/", () =>
        HttpResponse.json({ error: { code: "no_open_shift", message: "x", field_errors: {}, trace_id: "t" } }, { status: 409 }),
      ),
    );
    await openMoney();
    await userEvent.click(await screen.findByLabelText("كمبوزيت كلاس 1 16"));
    await userEvent.click(screen.getByRole("button", { name: ar["pt.money.billable_action"] }));
    expect(await screen.findByRole("alert")).toHaveTextContent(ar["bill.err.no_open_shift"]);
  });

  it("puts the cashier on the invoice that already carries the procedure", async () => {
    // The 409 is only reachable from a stale list - the screen was open while a doctor completed the
    // procedure - which is exactly when the cashier is least sure what happened. The link to that
    // invoice is the one thing that answers it, and nothing pinned it (Main, 7 Dec).
    server.use(
      ...base,
      http.get("/api/v1/patients/7/billable/", () => HttpResponse.json([entry(1, "16", "كمبوزيت كلاس 1", "850.00")])),
      http.get("/api/v1/advances/", () => HttpResponse.json([])),
      http.post("/api/v1/invoices/from-completed/", () =>
        HttpResponse.json(
          {
            error: {
              code: "entry_already_invoiced",
              message: "x",
              field_errors: {},
              trace_id: "t",
              details: { invoice: 12 },
            },
          },
          { status: 409 },
        ),
      ),
    );
    await openMoney();
    await userEvent.click(await screen.findByLabelText("كمبوزيت كلاس 1 16"));
    await userEvent.click(screen.getByRole("button", { name: ar["pt.money.billable_action"] }));
    const link = await screen.findByTestId("blocked-invoice");
    expect(link).toHaveTextContent(ar["bill.open_invoice"]);
    expect(link).toHaveAttribute("href", "/invoices/12");
    // The sentence and the way out sit together in the one alert the cashier reads.
    expect(link.closest("[role=alert]")).toHaveTextContent(ar["bill.err.entry_already_invoiced"]);
  });

  it("takes a deposit and shows what is left of it", async () => {
    let sent: unknown;
    server.use(
      ...base,
      http.get("/api/v1/patients/7/billable/", () => HttpResponse.json([])),
      http.get("/api/v1/advances/", () => HttpResponse.json([])),
      http.post("/api/v1/advances/", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(
          { id: 3, patient: 7, patient_name: patient.full_name, method: "cash", amount: "1000.00", reference: "", note: "",
            received_at: "2026-12-04T09:10:00Z", invoice: null, applied: "0.00", left: "1000.00" },
          { status: 201 },
        );
      }),
    );
    await openMoney();
    await userEvent.type(await screen.findByLabelText(ar["pt.money.deposit_amount"]), "1000");
    await userEvent.type(screen.getByLabelText(ar["bill.note"]), "دفعة مقدمة");
    await userEvent.click(screen.getByRole("button", { name: ar["pt.money.deposit_action"] }));
    await waitFor(() =>
      expect(sent).toEqual({ patient: 7, method: "cash", amount: "1000.00", reference: "", note: "دفعة مقدمة" }),
    );
  });
});
