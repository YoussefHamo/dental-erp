import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = { ...receptionMe, permissions: ["invoices.read"] };

const patient = {
  id: 7, file_number: "MI-2026-0148", full_name: "هالة سامي محمود", branch: { id: 1, code: "MI" },
  phone: "0122 720 1234", age: 34, gender: "female", company_name: null,
  phone_raw: "01227201234", phone2: "", phone2_raw: "", national_id: null, birth_date: "1991-04-12",
  address: "", source: "walk_in", family_of: null, payer_type: "cash", company: null,
  medical_card_number: "", coverage_percent: "0.00", has_medical_alerts: false,
  can_read_medical: false, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

const statement = {
  patient: 7, patient_name: patient.full_name,
  rows: [
    { date: "2026-11-20", kind: "charge", label: "حشو كومبوزيت · 16", reference: "#512", amount: "2500.00", counts: true, balance: "2500.00" },
    { date: "2026-11-20", kind: "advance", label: "نقدي", reference: "", amount: "-1000.00", counts: true, balance: "1500.00" },
    { date: "2026-11-20", kind: "advance_used", label: "دفعة مقدمة على فاتورة", reference: "INV-2026-0031", amount: "1000.00", counts: false, balance: "1500.00" },
    { date: "2026-12-01", kind: "charge", label: "خلع · 38", reference: "INV-2026-0042", amount: "800.00", counts: true, balance: "2300.00" },
    { date: "2026-12-01", kind: "payment", label: "نقدي", reference: "INV-2026-0042", amount: "-2000.00", counts: true, balance: "300.00" },
    { date: "2026-12-05", kind: "credit", label: "رصيد لصالح المريض", reference: "INV-2026-0042", amount: "300.00", counts: false, balance: "300.00" },
  ],
  totals: { charged: "3300.00", paid: "3000.00", remaining: "300.00" },
};

beforeEach(() =>
  server.use(
    http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
    http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
    http.get("/api/v1/patients/7/statement/", () => HttpResponse.json(statement)),
    http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ patient: 7, balance: "300.00" })),
  ),
);

describe("the patient's statement", () => {
  it("puts the three totals on top and gives the credit its own line", async () => {
    renderApp("/patients/7/statement");

    expect(await screen.findByTestId("stmt-charged")).toHaveTextContent("3,300.00");
    expect(screen.getByTestId("stmt-paid")).toHaveTextContent("3,000.00");
    expect(screen.getByTestId("stmt-remaining")).toHaveTextContent("300.00");
    // A credit the clinic holds is a row of its own, and a row that only says where money went is
    // marked as not moving the balance (the deposit's use and the credit: two of them here).
    expect(screen.getByText("رصيد لصالح المريض")).toBeInTheDocument();
    expect(screen.getAllByText(ar["stmt.memo"], { exact: false })).toHaveLength(2);
    expect(screen.getByText(ar["stmt.note"])).toBeInTheDocument();
    // Every row carries its amount and the balance after it.
    expect(screen.getAllByText("1,500.00").length).toBe(2);
  });

  it("prints one sheet for the patient with the same figures", async () => {
    const printed = vi.fn();
    Object.defineProperty(window, "print", { value: printed, configurable: true, writable: true });
    renderApp("/patients/7/statement");

    await userEvent.click(await screen.findByRole("button", { name: ar["stmt.print"] }));

    const sheet = await screen.findByRole("document", { name: ar["print.clinic"] });
    expect(within(sheet).getByText("3,300.00")).toBeInTheDocument();
    expect(within(sheet).getByText(patient.full_name)).toBeInTheDocument();
    // The closing balance appears as the remaining total and as the last row's balance.
    expect(within(sheet).getAllByText("300.00").length).toBeGreaterThan(1);
    await waitFor(() => expect(printed).toHaveBeenCalled());
  });
});
