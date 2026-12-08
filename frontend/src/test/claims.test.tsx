import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { renderApp } from "./render";
import { http, HttpResponse, receptionMe, server } from "./server";

const managerMe = {
  ...receptionMe,
  id: 2,
  employee_id: "EMP-2001",
  full_name: "كريم حسن",
  role: { code: "branch_manager", name_ar: "مدير فرع", name_en: "Branch manager", all_branches: false },
  permissions: ["patients.read", "branches.read", "claims.read", "claims.manage", "companies.read"],
};

const BATCH = (id: number, status: string, month: string) => ({
  id,
  company: { id: 3, name: "شركة النيل للتأمين" },
  month,
  status,
  claimed: "4,200.00",
  paid: status === "paid" ? "4,200.00" : "0.00",
  lines_count: 3,
  submitted_at: status === "open" ? null : "2026-12-01T10:00:00Z",
  settled_at: status === "paid" ? "2026-12-05T10:00:00Z" : null,
  notes: "",
});

const BATCHES = [BATCH(31, "open", "2026-12-01"), BATCH(30, "submitted", "2026-11-01"), BATCH(29, "paid", "2026-10-01")];

const DETAIL = {
  ...BATCHES[1],
  lines: [
    {
      id: 1,
      entry: 501,
      patient: { id: 7, full_name: "نورهان سيد عبد الحميد" },
      tooth: "16",
      procedure: "علاج عصب",
      amount: "1200.00",
      claim_status: "approved",
      status: "unsettled",
      settled: "0.00",
      reason: "",
    },
    {
      id: 2,
      entry: 502,
      patient: { id: 8, full_name: "سلمى محمد فؤاد" },
      tooth: "26",
      procedure: "حشو عادي",
      amount: "700.00",
      claim_status: "approved",
      status: "short",
      settled: "400.00",
      reason: "الشركة حسبتها بسعر قديم",
    },
  ],
};

const COMPANIES = [{ id: 3, name: "شركة النيل للتأمين", is_active: true, kind: "percent" }];

/** The month as the screen writes it: "2026-11" reads "نوفمبر ٢٠٢٦". */
const monthLabel = (iso: string) => {
  const [year, month] = iso.slice(0, 7).split("-");
  return new Intl.DateTimeFormat("ar-EG", { month: "long", year: "numeric" }).format(
    new Date(Number(year), Number(month) - 1, 1),
  );
};

function mockClaims() {
  server.use(
    http.get("/api/v1/auth/me/", () => HttpResponse.json(managerMe)),
    http.get("/api/v1/claims/", () => HttpResponse.json(BATCHES)),
    http.get("/api/v1/claims/30/", () => HttpResponse.json(DETAIL)),
    http.get("/api/v1/companies/", () => HttpResponse.json(COMPANIES)),
  );
}

describe("claims", () => {
  it("lists the month's batches with their status", async () => {
    mockClaims();
    renderApp("/claims");
    expect(await screen.findByRole("heading", { name: ar["claims.title"] })).toBeInTheDocument();
    const row = (await screen.findByText(monthLabel("2026-11-01"))).closest("tr") as HTMLElement;
    expect(within(row).getByText(ar["claims.status.submitted"])).toBeInTheDocument();
    expect(within(row).getByText("4,200.00")).toBeInTheDocument();
  });

  it("opens a batch with its procedures and what the company carries", async () => {
    mockClaims();
    const user = userEvent.setup();
    renderApp("/claims");
    const row = (await screen.findByText(monthLabel("2026-11-01"))).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    expect(await within(panel).findByText("نورهان سيد عبد الحميد")).toBeInTheDocument();
    expect(within(panel).getByText("علاج عصب")).toBeInTheDocument();
    expect(within(panel).getByText("1200.00")).toBeInTheDocument();
  });

  it("says why a month with nothing to claim opens no batch", async () => {
    mockClaims();
    server.use(
      http.post("/api/v1/claims/", () =>
        HttpResponse.json(
          { error: { code: "claim_batch_empty", message: "There is nothing to claim this month." } },
          { status: 400 },
        ),
      ),
    );
    const user = userEvent.setup();
    renderApp("/claims");
    await user.click(await screen.findByRole("button", { name: ar["claims.new_batch"] }));
    const panel = await screen.findByRole("dialog");
    await user.selectOptions(within(panel).getByLabelText(ar["claims.company"]), "3");
    await user.selectOptions(within(panel).getByLabelText(ar["claims.month"]), "2026-09");
    await user.click(within(panel).getByRole("button", { name: ar["claims.open_batch"] }));
    expect(await within(panel).findByText(ar["claims.err.empty"])).toBeInTheDocument();
  });

  it("opens a new batch for a company and a month", async () => {
    mockClaims();
    let body: unknown = null;
    server.use(
      http.post("/api/v1/claims/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(BATCH(32, "open", "2026-09-01"), { status: 201 });
      }),
      http.get("/api/v1/claims/32/", () => HttpResponse.json({ ...BATCH(32, "open", "2026-09-01"), lines: [] })),
    );
    const user = userEvent.setup();
    renderApp("/claims");
    await user.click(await screen.findByRole("button", { name: ar["claims.new_batch"] }));
    const panel = await screen.findByRole("dialog");
    await user.selectOptions(within(panel).getByLabelText(ar["claims.company"]), "3");
    await user.selectOptions(within(panel).getByLabelText(ar["claims.month"]), "2026-09");
    await user.click(within(panel).getByRole("button", { name: ar["claims.open_batch"] }));
    await waitFor(() => expect(body).toEqual({ company: 3, month: "2026-09-01" }));
  });

  it("submits an open batch only after the confirm", async () => {
    mockClaims();
    let submitted = false;
    server.use(
      http.get("/api/v1/claims/31/", () => HttpResponse.json({ ...BATCH(31, "open", "2026-12-01"), lines: [] })),
      http.post("/api/v1/claims/31/submit/", () => {
        submitted = true;
        return HttpResponse.json(BATCH(31, "submitted", "2026-12-01"));
      }),
    );
    const user = userEvent.setup();
    renderApp("/claims");
    const row = (await screen.findByText(monthLabel("2026-12-01"))).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    await user.click(await within(panel).findByRole("button", { name: ar["claims.submit"] }));
    expect(submitted).toBe(false);
    await user.click(within(panel).getByRole("button", { name: ar["claims.submit_yes"] }));
    await waitFor(() => expect(submitted).toBe(true));
  });

  it("settles a submitted batch with what the company paid", async () => {
    mockClaims();
    let body: unknown = null;
    server.use(
      http.post("/api/v1/claims/30/settle/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(BATCH(30, "partial", "2026-11-01"));
      }),
    );
    const user = userEvent.setup();
    renderApp("/claims");
    const row = (await screen.findByText(monthLabel("2026-11-01"))).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    await user.type(await within(panel).findByLabelText(ar["claims.paid_amount"]), "3000");
    await user.click(within(panel).getByRole("button", { name: ar["claims.settle"] }));
    await waitFor(() => expect(body).toMatchObject({ paid: "3000.00" }));
  });

  it("answers one line on its own row, and the patient carries the rest", async () => {
    mockClaims();
    let body: unknown = null;
    server.use(
      http.post("/api/v1/claims/lines/1/settle/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          ...DETAIL.lines[0],
          status: "short",
          settled: "900.00",
          reason: "حسبتها بسعر قديم",
        });
      }),
    );
    const user = userEvent.setup();
    renderApp("/claims");
    const row = (await screen.findByText(monthLabel("2026-11-01"))).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");

    const waiting = (await within(panel).findByText("علاج عصب")).closest(".claim-line") as HTMLElement;
    expect(within(waiting).getByText(ar["claims.line.unsettled"])).toBeInTheDocument();
    expect(within(waiting).getByText("1200.00")).toBeInTheDocument();

    // An answered line carries the company's figure and what the patient now owes, and takes no
    // second answer: the money moved on the first one.
    const answered = within(panel).getByText("حشو عادي").closest(".claim-line") as HTMLElement;
    expect(within(answered).getByText("400.00")).toBeInTheDocument();
    expect(within(answered).getByText("300.00")).toBeInTheDocument();
    expect(within(answered).getByText(ar["claims.line.short"])).toBeInTheDocument();
    expect(within(answered).queryByRole("button", { name: ar["claims.line.answer_paid"] })).toBeNull();

    await user.click(within(waiting).getByRole("button", { name: ar["claims.line.answer_short"] }));
    const amountInput = within(waiting).getByLabelText(ar["claims.line.paid_of_line"]);
    // The box arrives empty: the line's own price is the one answer the server refuses as short.
    expect(amountInput).toHaveValue("");
    await user.type(amountInput, "900");
    await user.type(within(waiting).getByLabelText(ar["claims.line.reason"]), "حسبتها بسعر قديم");
    await user.click(within(waiting).getByRole("button", { name: ar["claims.line.save"] }));
    await waitFor(() =>
      expect(body).toEqual({ status: "short", paid: "900.00", reason: "حسبتها بسعر قديم" }),
    );
  });

  it("takes no line answer before the batch goes to the company", async () => {
    mockClaims();
    server.use(
      http.get("/api/v1/claims/31/", () =>
        HttpResponse.json({ ...BATCH(31, "open", "2026-12-01"), lines: [{ ...DETAIL.lines[0] }] }),
      ),
    );
    const user = userEvent.setup();
    renderApp("/claims");
    const row = (await screen.findByText(monthLabel("2026-12-01"))).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    expect(await within(panel).findByText("علاج عصب")).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: ar["claims.line.answer_paid"] })).toBeNull();
    expect(within(panel).queryByText(/مجموع ردود السطور/)).toBeNull();
  });

  it("sends someone without claims.read home", async () => {
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...managerMe, permissions: ["patients.read"] })));
    renderApp("/claims");
    await waitFor(() => expect(screen.queryByText(ar["claims.title"])).not.toBeInTheDocument());
  });
});
