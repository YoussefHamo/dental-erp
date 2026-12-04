import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import type { Shift } from "../features/billing/types";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = { ...receptionMe, permissions: ["invoices.read", "invoices.write", "payments.take", "shifts.manage"] };
const zero = { payments: "0.00", refunds: "0.00", net: "0.00" };
const shift: Shift = {
  id: 5, branch: { id: 1, code: "MI" }, cashier: { id: 1, full_name: "منى عبد الله" }, opened_at: "2026-12-04T07:00:00Z", closed_at: null,
  is_open: true, opening_float: "500.00", cash_collected: "2000.00", cash_refunded: "0.00", expected_cash: "2500.00", counted_cash: null, variance: null,
  by_method: { cash: zero, card: zero, vodafone_cash: zero, instapay: zero, orange_cash: zero }, late_collections: { count: 0, total: "0.00" },
  invoices_issued: 1, invoices_void: 0, drafts: 0, note: "", reviewed_by: null, reviewed_at: null,
};

beforeEach(() => server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json(me))));

describe("shift close screen", () => {
  it("shows the variance live and closes with the counted cash", async () => {
    let sent: unknown;
    server.use(
      http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
      http.post("/api/v1/shifts/5/close/", async ({ request }) => { sent = await request.json(); return HttpResponse.json({ ...shift, is_open: false, counted_cash: "2400.00", variance: "-100.00" }); }),
    );
    renderApp("/shift");
    expect(await screen.findByTestId("expected")).toHaveTextContent("2,500.00");
    await userEvent.type(screen.getByLabelText(ar["shift.counted"]), "2400");
    expect(screen.getByTestId("variance")).toHaveTextContent("-100.00");
    expect(screen.getByTestId("variance")).toHaveTextContent(ar["shift.short"]);
    await userEvent.click(screen.getByRole("button", { name: ar["shift.close"] }));
    await waitFor(() => expect(sent).toEqual({ counted_cash: "2400.00", note: "" }));
    expect(await screen.findByText(ar["shift.closed"], { exact: false })).toBeInTheDocument();
  });

  it("says why a close is refused when drafts remain", async () => {
    server.use(
      http.get("/api/v1/shifts/current/", () => HttpResponse.json(shift)),
      http.post("/api/v1/shifts/5/close/", () => HttpResponse.json({ error: { code: "shift_has_drafts", message: "x", field_errors: {}, trace_id: "t" } }, { status: 409 })),
    );
    renderApp("/shift");
    await userEvent.type(await screen.findByLabelText(ar["shift.counted"]), "2500");
    await userEvent.click(screen.getByRole("button", { name: ar["shift.close"] }));
    expect(await screen.findByRole("alert")).toHaveTextContent(ar["shift.err.shift_has_drafts"]);
  });
});

describe("invoice list", () => {
  it("lists invoices with server totals", async () => {
    server.use(http.get("/api/v1/invoices/", () => HttpResponse.json([{
      id: 9, number: "INV-MI-000009", status: "issued", paid_state: "partial", invoice_date: "2026-12-04", branch: { id: 1, code: "MI" },
      patient: { id: 3, full_name: "نورهان سيد", file_number: "MI-000123" }, doctor: { id: 7, full_name: "د. أحمد" }, total: "5800.00", paid: "2000.00", remaining: "3800.00",
    }])));
    renderApp("/invoices");
    expect(await screen.findByText("INV-MI-000009")).toBeInTheDocument();
    expect(screen.getByText("5,800.00")).toBeInTheDocument();
    expect(screen.getByText(ar["bill.state.partial"])).toBeInTheDocument();
  });
});
