import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { Patient } from "../features/patients/types";
import { ar } from "../i18n/ar";
import { renderApp } from "./render";
import { http, HttpResponse, receptionMe, server } from "./server";

const managerMe = {
  ...receptionMe,
  id: 2,
  employee_id: "EMP-2001",
  full_name: "كريم حسن",
  role: { code: "branch_manager", name_ar: "مدير فرع", name_en: "Branch manager", all_branches: false },
  permissions: [
    "patients.read",
    "branches.read",
    "chart.read",
    "approvals.read",
    "approvals.request",
    "approvals.decide",
    "companies.pick",
  ],
};

const APPROVALS = [
  {
    id: 11,
    entry: 501,
    patient: 7,
    patient_name: "نورهان سيد عبد الحميد",
    tooth: "16",
    procedure: "علاج عصب",
    company: { id: 3, name: "شركة النيل" },
    status: "requested",
    requested_amount: "1200.00",
    total_amount: "1200.00",
    total_overridden: false,
    patient_amount: "1200.00",
    approved_percent: null,
    approved_amount: null,
    reason: "",
    sent_at: "2026-12-02T09:00:00Z",
    decided_at: null,
    decided_by: null,
    reask_reason: "",
    previous_rejection: null,
  },
  {
    id: 10,
    entry: 500,
    patient: 7,
    patient_name: "نورهان سيد عبد الحميد",
    tooth: "26",
    procedure: "كمبوزيت كلاس 1",
    company: { id: 3, name: "شركة النيل" },
    status: "rejected",
    requested_amount: "600.00",
    total_amount: "600.00",
    total_overridden: false,
    patient_amount: "600.00",
    approved_percent: null,
    approved_amount: null,
    reason: "مش مغطاة في العقد",
    sent_at: "2026-11-28T09:00:00Z",
    decided_at: "2026-11-29T10:00:00Z",
    decided_by: { id: 4, full_name: "د. أحمد سمير" },
    reask_reason: "",
    previous_rejection: null,
  },
];

const COMPANIES = [{ id: 3, name: "شركة النيل", is_active: true, kind: "percent" }];

function mockApprovals(rows: unknown[] = APPROVALS) {
  server.use(
    http.get("/api/v1/auth/me/", () => HttpResponse.json(managerMe)),
    http.get("/api/v1/approvals/", ({ request }) => {
      const status = new URL(request.url).searchParams.get("status");
      const all = rows as typeof APPROVALS;
      return HttpResponse.json(status ? all.filter((r) => r.status === status) : all);
    }),
    http.get("/api/v1/companies/", () => HttpResponse.json(COMPANIES)),
  );
}

const patient: Patient = {
  id: 7, file_number: "MI-000007", full_name: "نورهان سيد عبد الحميد", branch: { id: 1, code: "MI" },
  phone: "+201002748815", phone_raw: "0100 274 8815", phone2: "", phone2_raw: "", age: 34, gender: "female",
  national_id: null, birth_date: "1992-11-02", has_medical_alerts: false, can_read_medical: true, address: "", source: "", family_of: null,
  payer_type: "corporate", company: { id: 3, name: "شركة النيل", is_active: true, kind: "percent" }, medical_card_number: "", coverage_percent: "80.00", company_name: "شركة النيل",
  allergies: "", chronic_conditions: "", current_medication: "", is_pregnant: null, is_smoker: false,
  medical_notes: "", notes: "", created_at: "2026-12-04T07:00:00Z", updated_at: "2026-12-04T07:00:00Z",
};

const types = [{ id: 5, code: "root_canal", name_ar: "علاج عصب", color: "#D97706", sort: 4 }];

const entry = (id: number, tooth: string, claim: string | null) => ({
  id,
  dentition: "permanent",
  tooth,
  procedure_type: types[0],
  surface: "whole",
  status: "planned",
  doctor: { id: 4, name: "د. أحمد سمير" },
  note: "",
  claim_status: claim,
  // the band the server reads off the money: rejected stays red, none stays muted
  claim_band: claim === "rejected" ? "rejected" : claim === "none" ? "none" : "waiting",
  created_at: "2026-12-01T09:00:00Z",
});

describe("approvals", () => {
  it("lists the waiting requests first and filters by the status chips", async () => {
    mockApprovals();
    renderApp("/approvals");
    expect(await screen.findByRole("heading", { name: ar["approvals.title"] })).toBeInTheDocument();
    // the default chip is the waiting queue
    expect(await screen.findByText("نورهان سيد عبد الحميد")).toBeInTheDocument();
    expect(screen.queryByText("مش مغطاة في العقد")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: ar["approvals.status.rejected"] }));
    expect(await screen.findByRole("button", { name: ar["perm.view"] })).toBeInTheDocument();
    const row = screen.getByText("كمبوزيت كلاس 1").closest("tr") as HTMLElement;
    expect(within(row).getByText(ar["approvals.status.rejected"])).toBeInTheDocument();
  });

  it("says on the card when the reversal landed after the claim went out", async () => {
    // The report keeps that row so the paper shows the disagreement; the card has to say why it is
    // still there (reviewer, 7 Dec).
    mockApprovals([{ ...APPROVALS[0]!, reversed_after_sent: true }]);
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    expect(within(panel).getByText(ar["approvals.reversed_after_sent"])).toBeInTheDocument();
  });

  it("draws no decision form on a card the server would refuse", async () => {
    // A reversed-after-sent row is still requested on paper, but deciding it answers 404, so the
    // form must not be there to be pressed (Youssef, 7 Dec).
    mockApprovals([{ ...APPROVALS[0]!, reversed_after_sent: true }]);
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    expect(within(panel).getByText(ar["approvals.reversed_after_sent"])).toBeInTheDocument();
    expect(within(panel).queryByLabelText(ar["approvals.split_company"])).toBeNull();
    expect(within(panel).queryByRole("button", { name: ar["approvals.cancel_request"] })).toBeNull();
  });

  it("keeps that line off a card whose reversal was ordinary", async () => {
    mockApprovals();
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    expect(within(panel).queryByText(ar["approvals.reversed_after_sent"])).toBeNull();
  });

  it("prints a money figure through the shared formatter, so it matches the batch table above it", async () => {
    mockApprovals();
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    // the API sends "1200.00"; every other money figure in the app prints it as "1,200.00"
    expect(within(row).getAllByText("1,200.00").length).toBeGreaterThan(0);
    expect(within(row).queryByText("1200.00")).not.toBeInTheDocument();
    // and the same figure in the drawer, with the split beside it
    await userEvent.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    expect(within(panel).getByLabelText(ar["approvals.total"])).toHaveValue("1200.00");
    const insurance = within(panel).getByLabelText(ar["approvals.insurance"]);
    await userEvent.clear(insurance);
    await userEvent.type(insurance, "720");
    expect(within(panel).getByText("480.00")).toBeInTheDocument();
  });

  it("sends the split the reviewer sets, and the patient carries the rest", async () => {
    mockApprovals();
    let body: unknown = null;
    server.use(
      http.post("/api/v1/approvals/11/decide/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...APPROVALS[0], status: "partial" });
      }),
    );
    const user = userEvent.setup();
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    const insurance = within(panel).getByLabelText(ar["approvals.insurance"]);
    await user.clear(insurance);
    await user.type(insurance, "720");
    // The patient's side is the remainder, read live, and the answer is named from the amounts.
    expect(within(panel).getByText("480.00")).toBeInTheDocument();
    expect(within(panel).getByText(ar["approvals.status.partial"])).toBeInTheDocument();
    await user.type(within(panel).getByLabelText(ar["approvals.reason"]), "باقي المبلغ على المريض");
    await user.click(within(panel).getByRole("button", { name: ar["approvals.save_answer"] }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toMatchObject({ insurance_amount: "720", reason: "باقي المبلغ على المريض" });
    // the total on the row was not edited, so it does not travel and nothing is marked overridden
    expect(body).not.toHaveProperty("total_amount");
  });

  it("refuses a zero share without the reason the company gave", async () => {
    mockApprovals();
    let called = false;
    server.use(
      http.post("/api/v1/approvals/11/decide/", () => {
        called = true;
        return HttpResponse.json(APPROVALS[0]);
      }),
    );
    const user = userEvent.setup();
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    const insurance = within(panel).getByLabelText(ar["approvals.insurance"]);
    await user.clear(insurance);
    await user.type(insurance, "0");
    await user.click(within(panel).getByRole("button", { name: ar["approvals.save_answer"] }));
    expect(await within(panel).findByText(ar["approvals.err.reason"])).toBeInTheDocument();
    expect(called).toBe(false);
  });

  it("tells the reviewer the frozen money does not add up instead of failing blind", async () => {
    // Main, 8 Dec: a row whose frozen shares do not add up to its own price cannot take an answer,
    // and the reviewer gets a sentence rather than a crash.
    mockApprovals();
    server.use(
      http.post("/api/v1/approvals/11/decide/", () =>
        HttpResponse.json(
          {
            error: {
              code: "frozen_money_does_not_add_up",
              message: "frozen money",
              field_errors: {},
              trace_id: "trace",
            },
          },
          { status: 409 },
        ),
      ),
    );
    const user = userEvent.setup();
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    const insurance = within(panel).getByLabelText(ar["approvals.insurance"]);
    await user.clear(insurance);
    await user.type(insurance, "720");
    await user.click(within(panel).getByRole("button", { name: ar["approvals.save_answer"] }));
    expect(
      await within(panel).findByText(ar["approvals.err.frozen_money"]),
    ).toBeInTheDocument();
  });

  it("prices one procedure at a total that is not the book price, and floors the patient at zero", async () => {
    mockApprovals();
    let body: unknown = null;
    server.use(
      http.post("/api/v1/approvals/11/decide/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...APPROVALS[0], status: "approved" });
      }),
    );
    const user = userEvent.setup();
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    const total = within(panel).getByLabelText(ar["approvals.total"]);
    await user.clear(total);
    await user.type(total, "1000");
    // a total that is not the book price says so on the form, so nobody reads it as the price list
    expect(within(panel).getByText(ar["approvals.overridden"])).toBeInTheDocument();
    const insurance = within(panel).getByLabelText(ar["approvals.insurance"]);
    await user.clear(insurance);
    await user.type(insurance, "1500");
    // the company cannot carry more than the total, so the patient owes nothing
    expect(within(panel).getByText("0.00")).toBeInTheDocument();
    expect(within(panel).getByText(ar["approvals.status.approved"])).toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: ar["approvals.save_answer"] }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toMatchObject({ total_amount: "1000", insurance_amount: "1500" });
  });

  it("takes a waiting request back after a confirm", async () => {
    mockApprovals();
    let cancelled = false;
    server.use(
      http.post("/api/v1/approvals/11/cancel/", () => {
        cancelled = true;
        return HttpResponse.json({ ...APPROVALS[0], status: "canceled" });
      }),
    );
    const user = userEvent.setup();
    renderApp("/approvals");
    const row = (await screen.findByText("علاج عصب")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    await user.click(within(panel).getByRole("button", { name: ar["approvals.cancel_request"] }));
    await user.click(within(panel).getByRole("button", { name: ar["approvals.cancel_yes"] }));
    await waitFor(() => expect(cancelled).toBe(true));
  });

  it("sends someone without approvals.read home", async () => {
    server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...managerMe, permissions: ["patients.read"] })));
    renderApp("/approvals");
    await waitFor(() => expect(screen.queryByText(ar["approvals.title"])).not.toBeInTheDocument());
  });

  it("shows a rejected procedure in red on the chart, with its reason and a second ask", async () => {
    let asked: unknown = null;
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(managerMe)),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })),
      http.get("/api/v1/patients/7/chart/", () =>
        HttpResponse.json({
          patient: 7,
          dentition: "permanent",
          entries: [entry(500, "26", "rejected"), entry(501, "16", "none")],
          tooth_conditions: [],
          procedure_types: types,
        }),
      ),
      http.get("/api/v1/approvals/", () =>
        HttpResponse.json([
          APPROVALS[1],
          {
            ...APPROVALS[1],
            id: 12,
            status: "canceled",
            reason: "",
            decided_at: null,
            decided_by: null,
          },
        ]),
      ),
      http.post("/api/v1/patients/7/chart/entries/", () => HttpResponse.json({})),
      http.post("/api/v1/chart/entries/500/approval/", async ({ request }) => {
        asked = await request.json();
        return HttpResponse.json(APPROVALS[1], { status: 201 });
      }),
    );
    const user = userEvent.setup();
    renderApp("/patients/7");
    await user.click(await screen.findByRole("tab", { name: ar["patients.tab.chart"] }));
    // the tooth itself carries the red marker
    const tooth = await screen.findByTestId("tooth-26");
    expect(tooth.querySelector(".tooth__claim--rejected")).not.toBeNull();
    // and the procedures table keeps the reason and the date visible
    const table = await screen.findByText(ar["pt.chart.entries"]);
    expect(table).toBeInTheDocument();
    // a later cancelled request must not hide the rejection it followed
    const row = (await screen.findByText("مش مغطاة في العقد", { exact: false })).closest("tr") as HTMLElement;
    expect(row.className).toContain("is-rejected");
    await user.click(within(row).getByRole("button", { name: ar["pt.chart.ask_again"] }));
    await user.type(within(row).getByLabelText(ar["pt.chart.ask_again"]), "العقد اتعدل");
    await user.click(within(row).getByRole("button", { name: ar["pt.chart.ask_send"] }));
    await waitFor(() => expect(asked).toEqual({ reason: "العقد اتعدل" }));
  });
});
