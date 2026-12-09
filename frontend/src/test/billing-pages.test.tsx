import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import type { Shift } from "../features/billing/types";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = { ...receptionMe, permissions: ["invoices.read", "invoices.write", "payments.take", "shifts.manage"] };
const zero = { payments: "0.00", refunds: "0.00", net: "0.00", deposits: "0.00" };
const shift: Shift = {
  id: 5, branch: { id: 1, code: "MI" }, cashier: { id: 1, full_name: "منى عبد الله" }, opened_at: "2026-12-04T07:00:00Z", closed_at: null,
  counter: null, needs_counter: false,
  is_open: true, opening_float: "500.00", cash_collected: "2000.00", cash_refunded: "0.00", cash_deposits: "500.00",
  deposits: { count: 1, total: "500.00" }, expected_cash: "3000.00", counted_cash: null, variance: null,
  by_method: { cash: { ...zero, deposits: "500.00" }, card: zero, vodafone_cash: zero, instapay: zero, orange_cash: zero }, late_collections: { count: 0, total: "0.00" }, late_refunds: { count: 0, total: "0.00" },
  invoices_issued: 1, invoices_void: 0, drafts: 0, note: "", reviewed_by: null, reviewed_at: null, review_note: "", business_date: "2026-12-04", review_state: "open",
};

beforeEach(() => server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json(me))));

describe("shift close screen", () => {
  it("shows the variance live and closes with the counted cash", async () => {
    let sent: unknown;
    server.use(
      http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
      http.get("/api/v1/counters/", () => HttpResponse.json([])),
      http.post("/api/v1/shifts/5/close/", async ({ request }) => { sent = await request.json(); return HttpResponse.json({ ...shift, is_open: false, counted_cash: "2400.00", variance: "-100.00" }); }),
    );
    renderApp("/shift");
    expect(await screen.findByTestId("expected")).toHaveTextContent("3,000.00");
    await userEvent.type(screen.getByLabelText(ar["shift.counted"]), "2900");
    expect(screen.getByTestId("variance")).toHaveTextContent("-100.00");
    expect(screen.getByTestId("variance")).toHaveTextContent(ar["shift.short"]);
    await userEvent.click(screen.getByRole("button", { name: ar["shift.close"] }));
    await waitFor(() => expect(sent).toEqual({ counted_cash: "2900.00", note: "" }));
    expect(await screen.findByText(ar["shift.closed"], { exact: false })).toBeInTheDocument();
  });

  it("shows the cash deposits taken in the shift as money in the drawer", async () => {
    server.use(
      http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
      http.get("/api/v1/counters/", () => HttpResponse.json([])),
    );
    renderApp("/shift");
    expect(await screen.findByText(ar["shift.cash_deposits"])).toBeInTheDocument();
    expect(screen.getByTestId("cash-deposits")).toHaveTextContent("500.00");
    expect(screen.getByTestId("expected")).toHaveTextContent("3,000.00");
  });

  it("says why a close is refused when drafts remain", async () => {
    server.use(
      http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
      http.get("/api/v1/counters/", () => HttpResponse.json([])),
      http.post("/api/v1/shifts/5/close/", () => HttpResponse.json({ error: { code: "shift_has_drafts", message: "x", field_errors: {}, trace_id: "t" } }, { status: 409 })),
    );
    renderApp("/shift");
    await userEvent.type(await screen.findByLabelText(ar["shift.counted"]), "3000");
    await userEvent.click(screen.getByRole("button", { name: ar["shift.close"] }));
    expect(await screen.findByRole("alert")).toHaveTextContent(ar["shift.err.shift_has_drafts"]);
  });

  it("says the drawer has no counter, where the counter would be", async () => {
    server.use(
      http.get("/api/v1/shifts/current/", () => HttpResponse.json({ ...shift, needs_counter: true })),
      http.get("/api/v1/counters/", () => HttpResponse.json([])),
    );
    renderApp("/shift");
    expect(await screen.findByTestId("shift-needs-counter")).toHaveTextContent(ar["shift.needs_counter"]);
  });
});

const unpaidRefusal = (patients: { id: number; name: string; invoice_id: number; invoice_number: string; owed: string }[]) =>
  HttpResponse.json(
    { error: { code: "shift_unpaid_patients", message: "x", field_errors: {}, trace_id: "t", details: { patients } } },
    { status: 409 },
  );
const owing = [{ id: 3, name: "نورهان سيد", invoice_id: 9, invoice_number: "INV-MI-000009", owed: "850.00" }];

it("names the patients who still owe when the close is refused, and offers reception no override", async () => {
  server.use(
    http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
    http.get("/api/v1/counters/", () => HttpResponse.json([])),
    http.post("/api/v1/shifts/5/close/", () => unpaidRefusal(owing)),
  );
  renderApp("/shift");
  await userEvent.type(await screen.findByLabelText(ar["shift.counted"]), "3000");
  await userEvent.click(screen.getByRole("button", { name: ar["shift.close"] }));
  const card = await screen.findByTestId("shift-unpaid");
  expect(within(card).getByText("نورهان سيد")).toBeInTheDocument();
  expect(within(card).getByText("850.00")).toBeInTheDocument();
  expect(within(card).getByRole("link", { name: "INV-MI-000009" })).toHaveAttribute("href", "/invoices/9");
  expect(within(card).getByText(ar["shift.unpaid_ask_manager"])).toBeInTheDocument();
  expect(within(card).queryByLabelText(new RegExp(ar["shift.override_reason"]))).toBeNull();
  expect(await screen.findByRole("alert")).toHaveTextContent(ar["shift.err.unpaid_patients"]);
});

it("lets a manager close it on the cashier's behalf, and never without a written reason", async () => {
  server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, can_override_close: true })));
  let sent: Record<string, unknown> | null = null;
  let refused = false;
  server.use(
    http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
    http.get("/api/v1/counters/", () => HttpResponse.json([])),
    http.post("/api/v1/shifts/5/close/", async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      if (!refused) { refused = true; return unpaidRefusal(owing); }
      sent = body;
      return HttpResponse.json({ ...shift, is_open: false, counted_cash: "3000.00", variance: "0.00" });
    }),
  );
  renderApp("/shift");
  await userEvent.type(await screen.findByLabelText(ar["shift.counted"]), "3000");
  await userEvent.click(screen.getByRole("button", { name: ar["shift.close"] }));
  const card = await screen.findByTestId("shift-unpaid");
  const override = within(card).getByRole("button", { name: ar["shift.override_close"] });
  expect(override).toBeDisabled();
  await userEvent.type(within(card).getByLabelText(new RegExp(ar["shift.override_reason"])), "المريض مشي");
  expect(override).toBeEnabled();
  await userEvent.click(override);
  await waitFor(() => expect(sent).toMatchObject({ override_reason: "المريض مشي", counted_cash: "3000.00" }));
});

describe("invoice list", () => {
  it("lists invoices with server totals", async () => {
    server.use(http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)));
    server.use(http.get("/api/v1/invoices/", () => HttpResponse.json([{
      id: 9, number: "INV-MI-000009", status: "issued", paid_state: "partial", invoice_date: "2026-12-04", branch: { id: 1, code: "MI" },
      patient: { id: 3, full_name: "نورهان سيد", file_number: "MI-000123" }, doctor: { id: 7, full_name: "د. أحمد" }, total: "5800.00", paid: "2000.00", remaining: "3800.00",
    }])));
    renderApp("/invoices");
    expect(await screen.findByText("INV-MI-000009")).toBeInTheDocument();
    expect(screen.getByText("5,800.00")).toBeInTheDocument();
    expect(screen.getByText(ar["bill.state.partial"])).toBeInTheDocument();
  });

  it("says why the list is empty when the drawer has no counter, instead of nothing owed", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, money_own_shift: true })),
      http.get("/api/v1/shifts/current/", () => HttpResponse.json({ ...shift, needs_counter: true })),
      http.get("/api/v1/invoices/", () => HttpResponse.json([])),
    );
    renderApp("/invoices");
    expect(await screen.findByTestId("bill-empty-needs-counter")).toHaveTextContent(ar["bill.empty_needs_counter"]);
    expect(screen.queryByText(ar["bill.empty"])).toBeNull();
  });

  it("never claims the list is empty when the drawer behind it did not load", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, money_own_shift: true })),
      http.get("/api/v1/shifts/current/", () => HttpResponse.json({ error: { code: "server_error", message: "x", field_errors: {}, trace_id: "t" } }, { status: 500 })),
      http.get("/api/v1/invoices/", () => HttpResponse.json([])),
    );
    renderApp("/invoices");
    // Neither empty row is drawn while the drawer's own read stands failed: a failed read of the
    // drawer is not the same claim as "nothing is owed". Asserted before the alert, so this is the
    // claim the test fails on.
    await waitFor(() => expect(screen.queryByTestId("bill-empty")).toBeNull());
    expect(screen.queryByTestId("bill-empty-needs-counter")).toBeNull();
    expect(await screen.findByRole("alert")).toHaveTextContent(ar["bill.shift_load_error"]);
  });
});

const owedRow = (id: number, number: string) => ({
  id, number, status: "issued", paid_state: "partial", invoice_date: "2026-12-04", branch: { id: 1, code: "MI" },
  patient: { id: 3, full_name: "نورهان سيد", file_number: "MI-000123" }, doctor: { id: 7, full_name: "د. أحمد" },
  total: "850.00", paid: "200.00", remaining: "650.00",
});

it("asks the server for the bills that still owe money, and for everything one click away", async () => {
  const asked: string[] = [];
  server.use(
    http.get("/api/v1/invoices/", ({ request }) => {
      asked.push(new URL(request.url).search);
      return HttpResponse.json([owedRow(10, "INV-MI-000010")]);
    }),
  );
  renderApp("/invoices");
  expect(await screen.findByText("INV-MI-000010")).toBeInTheDocument();
  // The row says what is still owed, so nobody subtracts المدفوع from المطلوب in their head.
  expect(screen.getByRole("columnheader", { name: ar["bill.remaining_short"] })).toBeInTheDocument();
  expect(screen.getByText("650.00")).toBeInTheDocument();
  expect(screen.getByTestId("owed-count")).toHaveTextContent("1");
  await waitFor(() => expect(asked[0]).toContain("unpaid=1"));
  await userEvent.click(screen.getByRole("link", { name: ar["bill.show_all"] }));
  await waitFor(() => expect(asked.some((u) => !u.includes("unpaid=1"))).toBe(true));
  // Same page size in both views: a smaller page on one of them hides bills the other showed.
  const limits = asked.map((u) => new URLSearchParams(u).get("limit"));
  expect(limits.length).toBeGreaterThan(1);
  expect(new Set(limits).size).toBe(1);
  expect(limits[0]).toBe("201"); // a page of 200 plus the one row that proves there is more
});

it("narrows the list to one counter, and says who is sitting at it", async () => {
  const asked: string[] = [];
  server.use(
    http.get("/api/v1/counters/", () => HttpResponse.json([
      { id: 1, name: "كاونتر 1", open_shift: { id: 5, user: { id: 4, full_name: "منى عبد الله" } } },
      { id: 2, name: "كاونتر 2", open_shift: null },
    ])),
    http.get("/api/v1/invoices/", ({ request }) => {
      asked.push(new URL(request.url).search);
      return HttpResponse.json([]);
    }),
  );
  renderApp("/invoices");
  const select = await screen.findByLabelText(ar["bill.counter"]);
  expect(screen.getByRole("option", { name: "كاونتر 1 · منى عبد الله" })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: "كاونتر 2" })).toBeInTheDocument();
  await userEvent.selectOptions(select, "1");
  await waitFor(() => expect(asked.some((u) => u.includes("counter=1"))).toBe(true));
});

it("pins a cashier to their own counter instead of offering a choice", async () => {
  server.use(
    http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, id: 4, money_own_shift: true })),
    http.get("/api/v1/shifts/current/", () => HttpResponse.json({ ...shift, counter: { id: 1, name: "كونتر 1" } })),
    http.get("/api/v1/invoices/", () => HttpResponse.json([])),
  );
  renderApp("/invoices");
  await waitFor(() => expect(screen.getByTestId("money-scope")).toHaveTextContent("كونتر 1"));
  expect(screen.queryByLabelText(ar["bill.counter"])).toBeNull();
});

const err = (code: string, status = 409) => HttpResponse.json({ error: { code, message: "x", field_errors: {}, trace_id: "t" } }, { status });
const invoiceBase = {
  id: 9, number: null, status: "draft", paid_state: "unpaid", invoice_date: "2026-12-04", branch: { id: 1, code: "MI" },
  patient: { id: 3, full_name: "نورهان سيد", file_number: "MI-000123" }, doctor: { id: 7, full_name: "د. أحمد" },
  total: "850.00", paid: "0.00", remaining: "850.00", appointment: null, shift: 5, notes: "", discount_reason: "", void_reason: "", issued_at: null,
  gross: "850.00", discount: "0.00", invoice_discount: "0.00", credit: "0.00", payments: [], installments: null, patient_balance: "850.00", refund_requests: [], pending_refund: null,
  lines: [{ id: 1, procedure: 2, name_ar: "حشو كومبوزيت", tooth: "", doctor: { id: 7, full_name: "د. أحمد" }, quantity: 1, unit_price: "850.00", discount: "0.00", discount_reason: "", total: "850.00", kind: "charge", is_reversal: false }],
};

describe("invoice page collect", () => {
  const common = () => server.use(
    http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
    http.get("/api/v1/schedule/", () => HttpResponse.json({ date: "2026-12-04", branch: { id: 1, code: "MI" }, doctors: [{ id: 7, full_name: "د. أحمد", hours: null }], appointments: [], waitlist: [] })),
    http.get("/api/v1/billing/procedures/", () => HttpResponse.json([])),
    http.get("/api/v1/patients/3/balance/", () => HttpResponse.json({ patient: 3, balance: "850.00" })),
  );

  it("never sends a payment above the remaining amount", async () => {
    let calls = 0;
    common();
    server.use(
      http.get("/api/v1/invoices/9/", () => HttpResponse.json(invoiceBase)),
      http.put("/api/v1/invoices/9/", () => { calls++; return HttpResponse.json(invoiceBase); }),
      http.post("/api/v1/invoices/9/issue/", () => { calls++; return HttpResponse.json(invoiceBase); }),
      http.post("/api/v1/invoices/9/payments/", () => { calls++; return HttpResponse.json(invoiceBase); }),
    );
    renderApp("/invoices/9");
    await userEvent.type(await screen.findByLabelText(ar["bill.amount_now"]), "900");
    await userEvent.click(screen.getByRole("button", { name: new RegExp(ar["bill.collect"]) }));
    expect((await screen.findAllByText(ar["bill.err.over_remaining"])).length).toBeGreaterThan(0);
    expect(calls).toBe(0);
  });

  it("keeps the issued invoice on screen with the reason when the payment step is refused", async () => {
    common();
    let issuedNow = false;
    server.use(
      http.get("/api/v1/invoices/9/", () => HttpResponse.json(issuedNow ? { ...invoiceBase, status: "issued", number: "INV-MI-000001" } : invoiceBase)),
      http.put("/api/v1/invoices/9/", () => HttpResponse.json(invoiceBase)),
      http.post("/api/v1/invoices/9/issue/", () => { issuedNow = true; return HttpResponse.json({ ...invoiceBase, status: "issued", number: "INV-MI-000001" }); }),
      http.post("/api/v1/invoices/9/payments/", () => err("overpayment")),
      http.get("/api/v1/invoices/9/receipt/", () => err("x")),
    );
    renderApp("/invoices/9");
    await userEvent.type(await screen.findByLabelText(ar["bill.amount_now"]), "500");
    await userEvent.click(screen.getByRole("button", { name: new RegExp(ar["bill.collect"]) }));
    expect(await screen.findAllByText(ar["bill.err.overpayment"])).not.toHaveLength(0);
    await waitFor(() => expect(screen.getAllByText("INV-MI-000001").length).toBeGreaterThan(0));
  });

  it("collects on the doctor written on an issued bill, without asking for one", async () => {
    common();
    let paid: Record<string, unknown> | null = null;
    const issued = { ...invoiceBase, status: "issued", number: "INV-MI-000001", paid: "0.00", remaining: "850.00" };
    server.use(
      http.get("/api/v1/invoices/9/", () => HttpResponse.json(issued)),
      http.get("/api/v1/invoices/9/receipt/", () => err("x")),
      http.post("/api/v1/invoices/9/payments/", async ({ request }) => { paid = (await request.json()) as Record<string, unknown>; return HttpResponse.json(issued); }),
    );
    renderApp("/invoices/9");
    // Wait for the saved bill itself, not the new-invoice frame that renders first.
    expect(await screen.findAllByText("INV-MI-000001")).not.toHaveLength(0);
    // The bill already says whose it is, and there is no field to answer a question in.
    expect(screen.getByText("د. أحمد")).toBeInTheDocument();
    expect(screen.queryByText(ar["bill.need_doctor"])).toBeNull();
    expect(screen.queryByLabelText(ar["bill.doctor"])).toBeNull();
    await userEvent.type(await screen.findByLabelText(ar["bill.amount_now"]), "850");
    await userEvent.click(screen.getByRole("button", { name: ar["bill.collect"] }));
    await waitFor(() => expect(paid).toMatchObject({ amount: "850.00", method: "cash" }));
    expect(screen.queryByText(ar["bill.need_doctor"])).toBeNull();
  });

  it("says in a sentence when a saved bill has no doctor, instead of asking again", async () => {
    common();
    server.use(
      http.get("/api/v1/invoices/9/", () => HttpResponse.json({ ...invoiceBase, status: "issued", number: "INV-MI-000001", doctor: null })),
      http.get("/api/v1/invoices/9/receipt/", () => err("x")),
    );
    renderApp("/invoices/9");
    expect(await screen.findByText(ar["bill.no_doctor"])).toBeInTheDocument();
    expect(screen.queryByLabelText(ar["bill.doctor"])).toBeNull();
    expect(screen.getByRole("button", { name: new RegExp(ar["bill.collect"]) })).toBeDisabled();
  });

  it("asks for a reason in a dialog before voiding", async () => {
    common();
    let body: unknown;
    server.use(
      http.get("/api/v1/invoices/9/", () => HttpResponse.json({ ...invoiceBase, status: "issued", number: "INV-MI-000001" })),
      http.get("/api/v1/invoices/9/receipt/", () => err("x")),
      http.post("/api/v1/invoices/9/void/", async ({ request }) => { body = await request.json(); return HttpResponse.json({ ...invoiceBase, status: "void" }); }),
    );
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: [...me.permissions, "invoices.void"] })));
    renderApp("/invoices/9");
    await userEvent.click(await screen.findByRole("button", { name: ar["bill.void"] }));
    await userEvent.click(screen.getByRole("button", { name: ar["bill.void_confirm"] }));
    expect(await screen.findByText(ar["bill.reason_needed"])).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(ar["bill.void_reason"]), "غلط في الفاتورة");
    await userEvent.click(screen.getByRole("button", { name: ar["bill.void_confirm"] }));
    await waitFor(() => expect(body).toEqual({ reason: "غلط في الفاتورة" }));
  });

  it("asks the reviewer for a refund, and blocks an amount above what the payment holds", async () => {
    common();
    let calls = 0;
    let body: unknown = null;
    const pay = { id: 4, kind: "payment", method: "cash", amount: "300.00", reference: "", payer_name: "", note: "", reason: "", refund_of: null, late_collection: false, received_at: "2026-12-04T09:00:00Z", shift: 5, cashier: null };
    server.use(
      http.get("/api/v1/invoices/9/", () => HttpResponse.json({ ...invoiceBase, status: "issued", number: "INV-MI-000001", paid: "300.00", remaining: "550.00", payments: [pay] })),
      http.get("/api/v1/invoices/9/receipt/", () => err("x")),
      http.post("/api/v1/refund-requests/new/", async ({ request }) => { calls++; body = await request.json(); return HttpResponse.json({ id: 1 }, { status: 201 }); }),
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: [...me.permissions, "payments.refund_request"] })),
    );
    renderApp("/invoices/9");
    // The desk asks; it never pays out from here without an approval (MONEY-RULES 39).
    await userEvent.click(await screen.findByRole("button", { name: ar["bill.refund"] }));
    const amt = screen.getByLabelText(ar["bill.refund_amount"]);
    await userEvent.clear(amt); await userEvent.type(amt, "400");
    await userEvent.type(screen.getByLabelText(ar["bill.refund_reason"]), "سعر غلط");
    await userEvent.click(screen.getByRole("button", { name: ar["bill.refund_send"] }));
    expect(await screen.findByText(ar["bill.refund_over"])).toBeInTheDocument();
    expect(calls).toBe(0);
    await userEvent.clear(amt); await userEvent.type(amt, "300");
    await userEvent.click(screen.getByRole("button", { name: ar["bill.refund_send"] }));
    await waitFor(() => expect(body).toEqual({ payment: 4, amount: "300.00", reason: "سعر غلط" }));
  });

  it("shows an approval nobody has paid yet, and pays it out at the desk", async () => {
    common();
    let paid = 0;
    const pay = { id: 4, kind: "payment", method: "cash", amount: "300.00", reference: "", payer_name: "", note: "", reason: "", refund_of: null, late_collection: false, received_at: "2026-12-04T09:00:00Z", shift: 5, cashier: null };
    const approved = {
      id: 7, status: "approved", amount: "100.00", reason: "سعر غلط", branch: { id: 1, code: "MI" },
      invoice: { id: 9, number: "INV-MI-000001" }, patient: { id: 2, full_name: "نورهان سيد", file_number: "MI-000123" },
      company: null, payment: { id: 4, method: "cash", amount: "300.00", reference: "", received_at: "2026-12-04T09:00:00Z", late_collection: false },
      requested_by: { id: 3, full_name: "منى عبد الله" }, requested_at: "2026-12-05T09:00:00Z",
      decided_by: { id: 8, full_name: "هبة محمود" }, decided_at: "2026-12-05T10:00:00Z", decision_note: "",
      paid_payment: null, paid_by: null, paid_at: null, voucher_print_count: 0,
      voucher_first_printed_at: null, voucher_first_printed_by: null, voucher_last_printed_at: null, voucher_last_printed_by: null,
      canceled_by: null, canceled_at: null, cancel_note: "",
    };
    server.use(
      http.get("/api/v1/invoices/9/", () => HttpResponse.json({ ...invoiceBase, status: "issued", number: "INV-MI-000001", paid: "300.00", remaining: "550.00", payments: [pay], refund_requests: [approved], pending_refund: { id: 7, amount: "100.00", approved_at: approved.decided_at } })),
      http.get("/api/v1/invoices/9/receipt/", () => err("x")),
      http.post("/api/v1/refund-requests/7/pay/", () => { paid++; return HttpResponse.json({ ...approved, status: "paid", paid_payment: 12 }); }),
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: [...me.permissions, "payments.refund_execute"] })),
    );
    renderApp("/invoices/9");
    expect(await screen.findByText(new RegExp(ar["bill.refund_approved"]))).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: ar["bill.refund_pay"] }));
    await waitFor(() => expect(paid).toBe(1));
  });
});

describe("an invoice after an undo", () => {
  const common = () => server.use(
    http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
    http.get("/api/v1/schedule/", () => HttpResponse.json({ date: "2026-12-04", branch: { id: 1, code: "MI" }, doctors: [{ id: 7, full_name: "د. أحمد", hours: null }], appointments: [], waitlist: [] })),
    http.get("/api/v1/billing/procedures/", () => HttpResponse.json([])),
    http.get("/api/v1/patients/3/balance/", () => HttpResponse.json({ patient: 3, balance: "0.00" })),
    http.get("/api/v1/invoices/9/receipt/", () => err("x")),
  );
  const charge = { id: 1, procedure: 2, name_ar: "حشو كومبوزيت", tooth: "26", doctor: { id: 7, full_name: "د. أحمد" }, quantity: 1, unit_price: "3000.00", discount: "0.00", discount_reason: "", total: "3000.00", kind: "charge", is_reversal: false };
  const reversal = { ...charge, id: 2, kind: "reversal", is_reversal: true };

  it("renders the reversal negative, the credit as its own row, and no payment box", async () => {
    common();
    const undone = {
      ...invoiceBase, status: "issued", number: "INV-MI-000001", paid_state: "paid",
      gross: "0.00", total: "0.00", paid: "3000.00", credit: "3000.00", remaining: "0.00",
      lines: [charge, reversal],
    };
    server.use(http.get("/api/v1/invoices/9/", () => HttpResponse.json(undone)));
    renderApp("/invoices/9");
    // The line beside the charge, negative and labelled - the printed lines add up to الإجمالي.
    expect(await screen.findByText(ar["bill.reversal"], { exact: false })).toBeInTheDocument();
    expect(screen.getAllByText("-3,000.00").length).toBeGreaterThan(0);
    expect(screen.getAllByText(ar["bill.credit"]).length).toBeGreaterThan(0);
    // Settled: the payment box is replaced by a line that says so, and المتبقي is 0, never -850.
    expect(screen.queryByLabelText(ar["bill.amount_now"])).toBeNull();
    expect(screen.getAllByText(ar["bill.settled"], { exact: false }).length).toBeGreaterThan(0);
    // the body is there when there is a credit to name
    const settledCard = screen.getByText(ar["bill.settled"], { exact: false }).closest(".card") as HTMLElement;
    expect(settledCard.querySelector(".pay__body")).not.toBeNull();
  });

  it("shows the credit a bill took as its own line, with the bill it came from", async () => {
    common();
    const settled = {
      ...invoiceBase, status: "issued", number: "INV-MI-000003", paid_state: "paid",
      gross: "255.00", total: "255.00", paid: "255.00", credit: "0.00", remaining: "0.00",
      credit_applied: "255.00",
      credit_uses: [{ id: 1, amount: "255.00", used_at: null, from_invoice: { id: 4, number: "INV-MI-000001" } }],
      lines: [charge],
    };
    server.use(http.get("/api/v1/invoices/9/", () => HttpResponse.json(settled)));
    renderApp("/invoices/9");
    const row = await screen.findByTestId("bill-credit-taken");
    expect(row).toHaveTextContent(ar["bill.credit_taken"]);
    expect(row).toHaveTextContent("INV-MI-000001");
    expect(row).toHaveTextContent("255.00");
  });

  it("calls a bill reversed down to nothing settled, and says it once", async () => {
    common();
    // The live case (INV-MI-000018): the charge was reversed away, so nothing is owed and nothing
    // was ever paid, and the server still reports paid_state "unpaid" because no payment exists.
    const reversed = {
      ...invoiceBase, status: "issued", number: "INV-MI-000018", paid_state: "unpaid",
      gross: "0.00", total: "0.00", paid: "0.00", credit: "0.00", remaining: "0.00",
      lines: [charge, reversal],
    };
    server.use(http.get("/api/v1/invoices/9/", () => HttpResponse.json(reversed)));
    renderApp("/invoices/9");
    // المتبقي is 0.00, so the chip may not say unpaid
    expect((await screen.findAllByText("INV-MI-000018")).length).toBeGreaterThan(0);
    expect(screen.getByText(ar["bill.state.settled"])).toBeInTheDocument();
    expect(screen.queryByText(ar["bill.state.unpaid"])).toBeNull();
    // and the settled sentence is said once, not in the card and again under the items
    expect(screen.getAllByText(ar["bill.settled"], { exact: false })).toHaveLength(1);
    expect(screen.queryByLabelText(ar["bill.amount_now"])).toBeNull();
    // and the settled card has no body at all when there is no credit to name (reviewer, 7 Dec)
    const card = screen.getByText(ar["bill.settled"], { exact: false }).closest(".card") as HTMLElement;
    expect(card.querySelector(".pay__body")).toBeNull();
  });
});

describe("the refund queue", () => {
  // A paid voucher that came out of the printer twice names who pulled it the last time (reviewer, 6 Dec).
  const paid = {
    id: 7, status: "paid", amount: "100.00", reason: "سعر غلط", branch: { id: 1, code: "MI" },
    invoice: { id: 9, number: "INV-MI-000001" }, patient: { id: 2, full_name: "نورهان سيد", file_number: "MI-000123" },
    company: null, payment: { id: 4, method: "cash", amount: "300.00", reference: "", received_at: "2026-12-04T09:00:00Z", late_collection: false },
    requested_by: { id: 3, full_name: "منى عبد الله" }, requested_at: "2026-12-05T09:00:00Z",
    decided_by: { id: 8, full_name: "هبة محمود" }, decided_at: "2026-12-05T10:00:00Z", decision_note: "",
    paid_payment: 12, paid_by: { id: 3, full_name: "منى عبد الله" }, paid_at: "2026-12-05T11:00:00Z",
    // Reception printed it, the manager reprinted it: the last line names the manager, the first the receptionist.
    voucher_print_count: 2,
    voucher_first_printed_at: "2026-12-05T11:00:00Z", voucher_first_printed_by: { id: 3, full_name: "منى عبد الله" },
    voucher_last_printed_at: "2026-12-06T10:00:00Z", voucher_last_printed_by: { id: 8, full_name: "كريم سامي" },
    canceled_by: null, canceled_at: null, cancel_note: "",
  };

  it("shows a paid refund and names who reprinted the voucher", async () => {
    server.use(
      http.get("/api/v1/refund-requests/", ({ request }) =>
        HttpResponse.json({ results: new URL(request.url).searchParams.get("status") === "paid" ? [paid] : [] })),
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...me, permissions: [...me.permissions, "payments.refund_approve"] })),
    );
    renderApp("/refunds");
    expect(await screen.findByText(ar["refund.paid"])).toBeInTheDocument();
    const line = await screen.findByTestId("voucher-prints");
    expect(line).toHaveTextContent(ar["refund.voucher_last"]);
    expect(line).toHaveTextContent("كريم سامي");   // the last copy
    expect(line).toHaveTextContent(ar["refund.voucher_first"]);
    expect(line).toHaveTextContent("منى عبد الله"); // the original
    expect(line).toHaveTextContent("2");
  });
});

it("says nothing about owing when the branch has no invoices at all", async () => {
  server.use(http.get("/api/v1/invoices/", () => HttpResponse.json([])));
  renderApp("/invoices");
  expect(await screen.findByText(ar["bill.empty_owed"])).toBeInTheDocument();
  expect(screen.queryByTestId("owed-count")).toBeNull();
});

it("says the list could not be loaded instead of pretending nothing owes money", async () => {
  server.use(http.get("/api/v1/invoices/", () => HttpResponse.json({ error: { code: "boom", message: "x", field_errors: {}, trace_id: "t" } }, { status: 500 })));
  renderApp("/invoices");
  expect(await screen.findByTestId("list-error")).toHaveTextContent(ar["bill.err.list_failed"]);
  expect(screen.queryByText(ar["bill.empty_owed"])).toBeNull();
});

it("says older bills exist only when the server sent more than a page", async () => {
  const page = (n: number) => Array.from({ length: n }, (_, i) => owedRow(1000 + i, `INV-MI-00${1000 + i}`));
  const asked = { limit: "" };
  const answer = (n: number) =>
    http.get("/api/v1/invoices/", ({ request }) => {
      asked.limit = new URL(request.url).searchParams.get("limit") ?? "";
      return HttpResponse.json(page(n));
    });

  // Exactly a page: nothing is hidden, so the line must stay quiet. This is the case that made
  // the line lie, and it is why the list asks for one row more than a page (Youssef, 6 Dec).
  server.use(answer(200));
  const exact = renderApp("/invoices");
  expect(await screen.findByText("INV-MI-001000")).toBeInTheDocument();
  expect(screen.queryByTestId("list-more")).toBeNull();
  expect(asked.limit).toBe("201");
  exact.unmount();

  // A page and one more: the server had an older bill, so the line speaks, and the extra row is
  // only the tell - it is not shown as a bill.
  server.use(answer(201));
  const full = renderApp("/invoices");
  expect(await screen.findByTestId("list-more")).toHaveTextContent(ar["bill.list_more"]);
  expect(screen.queryByText("INV-MI-001200")).toBeNull();
  full.unmount();

  // A short list says nothing either.
  server.use(answer(3));
  const short = renderApp("/invoices");
  expect(await screen.findByText("INV-MI-001000")).toBeInTheDocument();
  expect(screen.queryByTestId("list-more")).toBeNull();
  short.unmount();
});

it("offers to open a shift when the server answers 200 with an empty body", async () => {
  // The live server says "no shift is open" by answering 200 with nothing in the body, not by 204.
  // The client threw on that empty body, the read went to error, and the guard hid the open form -
  // the deploy of the error sweep was rolled back for exactly this (7 Dec).
  server.use(
    http.get("/api/v1/shifts/current/", () => HttpResponse.text("", { status: 200 })),
    http.get("/api/v1/counters/", () => HttpResponse.json([])),
  );
  renderApp("/shift");
  expect(await screen.findByRole("button", { name: ar["shift.open"] })).toBeInTheDocument();
  expect(screen.queryByTestId("shift-load-error")).toBeNull();
});

it("opens the shift form when the server answers 204 for the current shift", async () => {
  // The endpoint's own way of saying "no shift is open" is 204 with no body. React Query v5 refuses
  // a query function that resolves to undefined, so a 204 that came back as undefined put the query
  // in error and hid the money door - the reviewer reproduced it live (7 Dec). A mocked 200 with a
  // null body cannot catch this, which is why no test did.
  server.use(
    http.get("/api/v1/shifts/current/", () => new HttpResponse(null, { status: 204 })),
    http.get("/api/v1/counters/", () => HttpResponse.json([])),
  );
  renderApp("/shift");
  expect(await screen.findByRole("button", { name: ar["shift.open"] })).toBeInTheDocument();
  expect(screen.queryByTestId("shift-load-error")).toBeNull();
});

it("does not offer a drawer without a counter when the branch runs counters", async () => {
  // ميامي runs counters and the server refuses a drawer with no counter (counter_required), so the
  // picker opening on "بدون كونتر" taught the cashier a move that cannot work (Main, 7 Dec).
  server.use(
    http.get("/api/v1/shifts/current/", () => new HttpResponse(null, { status: 204 })),
    http.get("/api/v1/counters/", () =>
      HttpResponse.json([
        { id: 4, name: "كونتر 1", open_shift: null },
        { id: 7, name: "كونتر بيدو", open_shift: null },
      ])),
  );
  renderApp("/shift");
  const select = await screen.findByLabelText(ar["shift.counter"]);
  expect(screen.queryByRole("option", { name: ar["shift.no_counter"] })).toBeNull();
  expect((select as HTMLSelectElement).value).toBe("4");
});

it("says the counter is the problem, on the counter field, when the server refuses for it", async () => {
  let sent: unknown;
  server.use(
    http.get("/api/v1/shifts/current/", () => new HttpResponse(null, { status: 204 })),
    http.get("/api/v1/counters/", () => HttpResponse.json([{ id: 4, name: "كونتر 1", open_shift: null }])),
    http.post("/api/v1/shifts/", async ({ request }) => {
      sent = await request.json();
      return HttpResponse.json(
        { error: { code: "counter_required", message: ar["shift.err.counter_required"], field_errors: {}, trace_id: "t" } },
        { status: 400 },
      );
    }),
  );
  renderApp("/shift");
  await userEvent.type(await screen.findByLabelText(ar["shift.float"]), "500");
  await userEvent.click(screen.getByRole("button", { name: ar["shift.open"] }));
  const said = await screen.findByText(ar["shift.err.counter_required"]);
  // It sits with the counter it is about, not in a banner about the amount and the reason.
  expect(said.closest(".field")).toContainElement(screen.getByLabelText(ar["shift.counter"]));
  expect(screen.queryByText(ar["bill.err.invalid"])).toBeNull();
  expect(sent).toMatchObject({ opening_float: "500.00", counter: 4 });
});

it("never offers to open a shift when it could not find out whether one is open", async () => {
  server.use(http.get("/api/v1/shifts/current/", () => err("server_error", 500)));
  renderApp("/shift");
  expect(await screen.findByTestId("shift-load-error")).toHaveTextContent(ar["shift.load_error"]);
  // The money door stays shut: no float box, no open button.
  expect(screen.queryByRole("button", { name: ar["shift.open"] })).toBeNull();
  expect(screen.queryByLabelText(ar["shift.counted"])).toBeNull();
  expect(screen.getByRole("button", { name: ar["common.retry"] })).toBeInTheDocument();
});


