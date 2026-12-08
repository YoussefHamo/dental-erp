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

const drawer = {
  id: 11, cashier: "منى عبد الله", counter: "درج 1",
  opened_at: "2026-12-01T07:12:00Z", closed_at: "2026-12-01T15:40:00Z", is_open: false,
};

const statement = {
  patient: 7, patient_name: patient.full_name,
  rows: [
    { date: "2026-11-20", kind: "charge", label: "حشو كومبوزيت · 16", reference: "#512", amount: "2500.00", counts: true, balance: "2500.00", payment_id: null, invoice_id: null, shift: null },
    { date: "2026-11-20", kind: "advance", label: "نقدي", reference: "", amount: "-1000.00", counts: true, balance: "1500.00", payment_id: null, invoice_id: null, shift: null },
    { date: "2026-11-20", kind: "advance_used", label: "دفعة مقدمة على فاتورة", reference: "INV-2026-0031", amount: "1000.00", counts: false, balance: "1500.00", payment_id: null, invoice_id: null, shift: null },
    { date: "2026-12-01", kind: "charge", label: "خلع · 38", reference: "INV-2026-0042", amount: "800.00", counts: true, balance: "2300.00", payment_id: null, invoice_id: 42, shift: null },
    { date: "2026-12-01", kind: "payment", label: "نقدي", reference: "INV-2026-0042", amount: "-2000.00", counts: true, balance: "300.00", payment_id: 5, invoice_id: 42, shift: drawer },
    { date: "2026-12-05", kind: "credit", label: "رصيد لصالح المريض", reference: "INV-2026-0042", amount: "300.00", counts: false, balance: "300.00", payment_id: null, invoice_id: null, shift: null },
  ],
  totals: { charged: "3300.00", paid: "3000.00", remaining: "300.00" },
};

/** One payment's receipt, from the server's own shape: the drawer it landed in, and what was left
 *  on the patient right after it rather than the bill's remaining today. */
const receipt = {
  clinic: { name_ar: "الجوهرة لطب الأسنان", name_en: "Aljawhara", branch_ar: "فرع ميامي", branch_code: "MI" },
  title: "إيصال تحصيل", number: "INV-2026-0042", barcode: "INV-2026-0042", status: "issued" as const,
  printed_for: "2026-12-01T11:24:00Z",
  patient: { full_name: patient.full_name, file_number: patient.file_number }, payer: null,
  lines: [{ name_ar: "خلع · 38", tooth: "38", quantity: 1, unit_price: "800.00", discount: "0.00", total: "800.00", kind: "charge" as const, is_reversal: false }],
  gross: "800.00", discount: "0.00", total: "800.00",
  bill_remaining_after: "300.00", remaining_after: "300.00", drawer,
  payment: {
    kind: "payment" as const, method: "cash" as const, amount: "500.00", reference: "", payer_name: "",
    late_collection: false, cashier: drawer.cashier, approved_by: "", approved_at: null, voucher: false,
  },
};

/** One bill's own paper, from the server's own shape: its line, its total, both payments against
 *  it, and what is left on it now - the only figure that moved after it was issued. */
const bill = {
  invoice: { id: 42, number: "INV-2026-0042", date: "2026-12-01", status: "issued" as const, doctor: "د. سارة فؤاد" },
  clinic: { name_ar: "الجوهرة لطب الأسنان", name_en: "Aljawhara", branch_ar: "فرع ميامي", branch_code: "MI" },
  patient: { id: 7, full_name: patient.full_name, file_number: patient.file_number },
  lines: [{ name_ar: "خلع · 38", tooth: "38", quantity: 1, unit_price: "800.00", discount: "0.00", total: "800.00", kind: "charge", is_reversal: false }],
  payments: [
    { payment_id: 4, date: "2026-12-01", kind: "payment", method: "نقدي", amount: "500.00", shift: drawer },
    { payment_id: 5, date: "2026-12-05", kind: "payment", method: "فيزا", amount: "200.00", shift: drawer },
  ],
  gross: "800.00", line_discount: "0.00", invoice_discount: "0.00",
  total: "800.00", paid: "700.00", credit: "0.00", cancelled: "0.00", remaining_now: "100.00",
  changed_after_issue: false, is_void: false,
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

  it("says which drawer took the payment and prints that one payment's receipt", async () => {
    const printed = vi.fn();
    Object.defineProperty(window, "print", { value: printed, configurable: true, writable: true });
    server.use(http.get("/api/v1/invoices/42/receipt/", () => HttpResponse.json(receipt)));
    renderApp("/patients/7/statement");

    const drawerLine = await screen.findByTestId("stmt-drawer-5");
    expect(drawerLine).toHaveTextContent(drawer.cashier);
    expect(drawerLine).toHaveTextContent("درج 1");
    expect(drawerLine).toHaveTextContent(ar["stmt.shift_closed"]);

    await userEvent.click(screen.getByRole("button", { name: ar["stmt.receipt"] }));

    // The receipt names the drawer it went into and the balance as of that payment, and says
    // which balance it is printing.
    const after = await screen.findByTestId("receipt-remaining-after");
    expect(after).toHaveTextContent(ar["receipt.remaining_after"]);
    expect(within(screen.getByTestId("receipt-drawer")).getByText(new RegExp(drawer.cashier))).toBeInTheDocument();
    await waitFor(() => expect(printed).toHaveBeenCalled());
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
  it("prints one bill from its charge row's invoice number, and says which figure is as of now", async () => {
    const printed = vi.fn();
    Object.defineProperty(window, "print", { value: printed, configurable: true, writable: true });
    server.use(http.get("/api/v1/invoices/42/bill/", () => HttpResponse.json(bill)));
    renderApp("/patients/7/statement");

    // The charge row's invoice number is the way to that bill: the number is the button.
    await userEvent.click(await screen.findByRole("button", { name: `${ar["billp.print"]} INV-2026-0042` }));

    const sheet = await screen.findByRole("document", { name: ar["billp.title"] });
    expect(within(sheet).getByText("INV-2026-0042")).toBeInTheDocument();
    expect(within(sheet).getByText(patient.full_name, { exact: false })).toBeInTheDocument();
    // The bill's own total, then every payment against it, each on its own date.
    expect(within(sheet).getAllByText("800.00").length).toBeGreaterThan(0);
    expect(within(sheet).getByText("500.00")).toBeInTheDocument();
    expect(within(sheet).getByText("200.00")).toBeInTheDocument();
    // The one figure that moved after the bill was issued carries its own label.
    const now = within(sheet).getByTestId("bill-remaining-now");
    expect(now).toHaveTextContent(ar["billp.remaining_now"]);
    expect(now).toHaveTextContent("100.00");
    await waitFor(() => expect(printed).toHaveBeenCalled());
  });
  it("prints a cancelled bill as cancelled, with no amount note under the banner", async () => {
    const printed = vi.fn();
    Object.defineProperty(window, "print", { value: printed, configurable: true, writable: true });
    const cancelled = {
      ...bill,
      invoice: { ...bill.invoice, status: "void" as const },
      paid: "500.00", credit: "500.00", cancelled: "0.00", remaining_now: "0.00",
      changed_after_issue: true, is_void: true,
    };
    server.use(http.get("/api/v1/invoices/42/bill/", () => HttpResponse.json(cancelled)));
    renderApp("/patients/7/statement");

    await userEvent.click(await screen.findByRole("button", { name: `${ar["billp.print"]} INV-2026-0042` }));

    const sheet = await screen.findByRole("document", { name: ar["billp.title"] });
    // A cancelled bill asks for nothing, and the paper says so in its own line rather than
    // leaving the reader to find a quiet word in the header.
    expect(within(sheet).getByTestId("bill-void")).toHaveTextContent(ar["billp.voided"]);
    expect(within(sheet).getByTestId("bill-remaining-now")).toHaveTextContent("0.00");
    expect(within(sheet).getByTestId("bill-credit")).toHaveTextContent("500.00");
    // Nothing was cancelled by value on a void bill, so the amount note must not print at all:
    // "أُلغيت أعمال ... بقيمة 0.00" under a banner that already says the bill is void is a
    // contradiction and a false amount (review, 8 Dec). The banner says it.
    expect(within(sheet).queryByTestId("bill-changed")).toBeNull();
    await waitFor(() => expect(printed).toHaveBeenCalled());
  });
  it("says how much came off when the work was reversed after issue", async () => {
    const printed = vi.fn();
    Object.defineProperty(window, "print", { value: printed, configurable: true, writable: true });
    const reversed = { ...bill, cancelled: "800.00", changed_after_issue: true, is_void: false };
    server.use(http.get("/api/v1/invoices/42/bill/", () => HttpResponse.json(reversed)));
    renderApp("/patients/7/statement");

    await userEvent.click(await screen.findByRole("button", { name: `${ar["billp.print"]} INV-2026-0042` }));

    const sheet = await screen.findByRole("document", { name: ar["billp.title"] });
    expect(within(sheet).queryByTestId("bill-void")).toBeNull();
    const changed = within(sheet).getByTestId("bill-changed");
    expect(changed).toHaveTextContent(ar["billp.changed_before"]);
    expect(changed).toHaveTextContent("800.00");
    await waitFor(() => expect(printed).toHaveBeenCalled());
  });
});
