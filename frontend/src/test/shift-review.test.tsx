import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { renderApp } from "./render";
import { http, HttpResponse, managerMe, server } from "./server";

const me = {
  ...managerMe,
  permissions: ["shifts.review", "shifts.manage", "invoices.read", "branches.read"],
};

const METHODS = ["cash", "card", "vodafone_cash", "instapay", "orange_cash"] as const;

const shift = (over: Record<string, unknown> = {}) => ({
  id: 9,
  branch: { id: 2, code: "SM" },
  cashier: { id: 4, full_name: "منى عبد الله" },
  opened_at: "2026-12-04T09:00:00+02:00",
  closed_at: "2026-12-04T21:10:00+02:00",
  is_open: false,
  opening_float: "0.00",
  cash_collected: "850.00",
  cash_refunded: "0.00",
  expected_cash: "850.00",
  counted_cash: "800.00",
  variance: "-50.00",
  by_method: Object.fromEntries(
    METHODS.map((m) => [
      m,
      m === "cash"
        ? { payments: "850.00", refunds: "0.00", net: "850.00" }
        : m === "card"
          ? { payments: "300.00", refunds: "0.00", net: "300.00" }
          : { payments: "0.00", refunds: "0.00", net: "0.00" },
    ]),
  ),
  late_collections: { count: 0, total: "0.00" },
  late_refunds: { count: 0, total: "0.00" },
  invoices_issued: 2,
  invoices_void: 0,
  drafts: 0,
  note: "",
  business_date: "2026-12-04",
  review_state: "pending",
  reviewed_by: null,
  reviewed_at: null,
  review_note: "",
  ...over,
});

const base = [http.get("/api/v1/auth/me/", () => HttpResponse.json(me))];

describe("the shift review screen", () => {
  it("lists the branch's shifts with the variance and what still waits for a manager", async () => {
    server.use(
      ...base,
      http.get("/api/v1/shifts/", () =>
        HttpResponse.json({
          results: [
            shift(),
            shift({
              id: 8,
              business_date: "2026-12-03",
              counted_cash: "850.00",
              variance: "0.00",
              review_state: "reviewed",
              reviewed_by: "كريم حسن",
            }),
            shift({ id: 10, counted_cash: "880.00", variance: "30.00", business_date: "2026-12-02" }),
          ],
          unreviewed: 3,
          unreviewed_in_range: 2,
        }),
      ),
    );
    renderApp("/shift/review");
    await screen.findByText("4 ديسمبر 2026");
    const rows = screen
      .getAllByRole("row")
      .filter((r) => within(r).queryAllByRole("cell").length === 9);
    expect(rows).toHaveLength(3);
    // the shortfall shows its sign and its colour
    const varianceCell = within(rows[0] as HTMLElement).getAllByRole("cell")[6] as HTMLElement;
    expect(varianceCell.textContent).toContain("-50.00");
    expect(varianceCell.className).toContain("variance--short");
    // a surplus carries its plus, so the sign reads without the colour
    const surplus = within(rows[2] as HTMLElement).getAllByRole("cell")[6] as HTMLElement;
    expect(surplus.textContent).toContain("+30.00");
    // the state is a word, not a code
    expect(within(rows[0] as HTMLElement).getByText(ar["shift.review.state.pending"])).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText(ar["shift.review.state.reviewed"])).toBeInTheDocument();
    // and the count of what still needs a look is on the screen
    expect(screen.getByTestId("unreviewed").textContent).toContain("2");
    // and so is the pending shift that fell outside the window
    expect(screen.getByTestId("older-pending").textContent).toContain("1");
  });

  it("shows one shift with what its cash is made of and a link to its invoices", async () => {
    server.use(
      ...base,
      http.get("/api/v1/shifts/9/", () => HttpResponse.json(shift({ note: "عد الدرج مرتين" }))),
      http.get("/api/v1/shifts/", () => HttpResponse.json({ results: [shift()], unreviewed: 1, unreviewed_in_range: 1 })),
    );
    renderApp("/shift/review/9");
    expect(await screen.findByTestId("expected")).toHaveTextContent("850.00");
    expect(screen.getByTestId("variance").textContent).toBe("-50.00");
    expect(screen.getByTestId("cashier-note")).toHaveTextContent("عد الدرج مرتين");
    // the composition: cash collected, card taken, and the net of each
    expect(screen.getAllByText("850.00").length).toBeGreaterThan(0);
    expect(screen.getAllByText("300.00").length).toBeGreaterThan(0);
    const link = screen.getByRole("link", { name: ar["shift.review.invoices_link"] });
    expect(link).toHaveAttribute("href", "/invoices?shift=9");
  });

  it("foots the column and leaves the drawer to its own line", async () => {
    const withDeposits = shift({
      cash_deposits: "600.00",
      deposits: { count: 2, total: "1200.00" },
      expected_cash: "700.00",
      counted_cash: "700.00",
      variance: "0.00",
      by_method: {
        ...shift().by_method,
        cash: { payments: "100.00", refunds: "0.00", net: "100.00", deposits: "600.00" },
        card: { payments: "0.00", refunds: "0.00", net: "0.00", deposits: "600.00" },
      },
    });
    server.use(
      ...base,
      http.get("/api/v1/shifts/9/", () => HttpResponse.json(withDeposits)),
      http.get("/api/v1/shifts/", () => HttpResponse.json({ results: [withDeposits], unreviewed: 0, unreviewed_in_range: 0 })),
    );
    renderApp("/shift/review/9");
    // the footer is the column's own total: cash 700.00 + card 600.00, float and the drawer excluded
    expect(await screen.findByTestId("column-total")).toHaveTextContent("1,300.00");
    // the drawer is its own line, and the cash row is what makes it up
    expect(screen.getByTestId("expected")).toHaveTextContent("700.00");
    const cells = (name: string) => {
      const row = screen.getAllByRole("row").find((r) => within(r).queryByText(name)) as HTMLElement;
      return within(row).getAllByRole("cell");
    };
    const last = (name: string) => {
      const c = cells(name);
      return c[c.length - 1]?.textContent;
    };
    expect(last(ar["bill.method.cash"])).toContain("700.00");
    expect(last(ar["bill.method.card"])).toContain("600.00");
  });

  it("refuses a review without a reason, then records it", async () => {
    let sent: unknown;
    let reviewed = false;
    server.use(
      ...base,
      http.get("/api/v1/shifts/9/", () =>
        HttpResponse.json(
          reviewed
            ? shift({
                review_state: "reviewed",
                reviewed_by: "كريم حسن",
                reviewed_at: "2026-12-05T01:00:00+02:00",
                review_note: "نقص 50 جنيه في الدرج",
              })
            : shift(),
        ),
      ),
      http.get("/api/v1/shifts/", () => HttpResponse.json({ results: [shift()], unreviewed: 1, unreviewed_in_range: 1 })),
      http.post("/api/v1/shifts/9/review/", async ({ request }) => {
        sent = await request.json();
        reviewed = true;
        return HttpResponse.json(shift({ review_state: "reviewed", reviewed_by: "كريم حسن" }));
      }),
    );
    renderApp("/shift/review/9");
    await userEvent.click(
      await screen.findByRole("button", { name: ar["shift.review.review_action"] }),
    );
    const dialog = await screen.findByRole("dialog");
    // a difference needs a reason before anything is sent
    await userEvent.click(within(dialog).getByRole("button", { name: ar["shift.review.confirm"] }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent(ar["shift.review.note_required"]);
    expect(sent).toBeUndefined();
    await userEvent.type(within(dialog).getByLabelText(/ملاحظة المراجعة/), "نقص 50 جنيه في الدرج");
    await userEvent.click(within(dialog).getByRole("button", { name: ar["shift.review.confirm"] }));
    await waitFor(() => expect(sent).toEqual({ note: "نقص 50 جنيه في الدرج" }));
    // the screen now says who reviewed it and why
    const done = await screen.findByTestId("reviewed-by");
    expect(done.textContent).toContain("كريم حسن");
    expect(done.textContent).toContain("نقص 50 جنيه في الدرج");
  });
  it("offers the close action only on an open drawer the server says this person may close", async () => {
    server.use(
      ...base,
      http.get("/api/v1/shifts/", () =>
        HttpResponse.json({
          results: [
            shift({ id: 9, is_open: true, closed_at: null, counted_cash: null, variance: null, review_state: "open", can_override_close: true }),
            shift({ id: 11, is_open: true, closed_at: null, counted_cash: null, variance: null, review_state: "open", can_override_close: false }),
            shift({ id: 12 }),
          ],
          unreviewed: 1,
          unreviewed_in_range: 1,
        }),
      ),
    );
    renderApp("/shift/review");
    expect(await screen.findByTestId("close-row-9")).toBeInTheDocument();
    // the server said no for this drawer, and a closed one has nothing to close
    expect(screen.queryByTestId("close-row-11")).toBeNull();
    expect(screen.queryByTestId("close-row-12")).toBeNull();
  });

  it("closes another cashier's drawer from its own page, with the patients named and a written reason", async () => {
    let sent: Record<string, unknown> | null = null;
    let refused = false;
    const owing = [{ id: 3, name: "نورهان سيد", invoice_id: 9, invoice_number: "INV-SM-000009", owed: "850.00" }];
    server.use(
      ...base,
      http.get("/api/v1/shifts/9/", () =>
        HttpResponse.json(shift({ is_open: true, closed_at: null, counted_cash: null, variance: null, review_state: "open", can_override_close: true })),
      ),
      http.get("/api/v1/shifts/", () => HttpResponse.json({ results: [], unreviewed: 0, unreviewed_in_range: 0 })),
      http.post("/api/v1/shifts/9/close/", async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        if (!refused) {
          refused = true;
          return HttpResponse.json(
            { error: { code: "shift_unpaid_patients", message: "x", field_errors: {}, trace_id: "t", details: { patients: owing } } },
            { status: 409 },
          );
        }
        sent = body;
        return HttpResponse.json(shift({ is_open: false, review_state: "pending", counted_cash: "850.00", variance: "0.00" }));
      }),
    );
    renderApp("/shift/review/9");
    await userEvent.click(await screen.findByTestId("close-other-shift"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText(ar["shift.counted"]), "850");
    await userEvent.click(within(dialog).getByRole("button", { name: ar["shift.close"] }));
    // the refusal names the patient and the bill, in the dialog, next to the button that was pressed
    const unpaid = await within(dialog).findByTestId("shift-unpaid");
    expect(within(unpaid).getByText("نورهان سيد")).toBeInTheDocument();
    expect(within(unpaid).getByRole("link", { name: "INV-SM-000009" })).toHaveAttribute("href", "/invoices/9");
    const override = within(unpaid).getByRole("button", { name: ar["shift.override_close"] });
    expect(override).toBeDisabled();
    await userEvent.type(within(unpaid).getByLabelText(new RegExp(ar["shift.override_reason"])), "الكاشير قفل الدرج وانا مش موجود");
    await userEvent.click(override);
    await waitFor(() =>
      expect(sent).toMatchObject({ counted_cash: "850.00", override_reason: "الكاشير قفل الدرج وانا مش موجود" }),
    );
  });
});
