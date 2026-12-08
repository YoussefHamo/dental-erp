import { screen, waitFor, within } from "@testing-library/react";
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

const types = [
  { id: 1, code: "composite1", name_ar: "كمبوزيت كلاس 1", color: "#2563EB", sort: 0 },
  { id: 5, code: "root_canal", name_ar: "علاج عصب", color: "#D97706", sort: 4 },
];

const chart = (entries: unknown[] = []) => ({
  patient: 7, dentition: "permanent", entries, tooth_conditions: [], procedure_types: types,
});

const base = (me: object) => [
  http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
  http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
  http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })),
];

const doctorMe = { ...receptionMe, role: { ...receptionMe.role, code: "doctor" }, permissions: ["patients.read", "branches.read", "chart.read", "chart.write", "chart.complete"] };
const readerMe = { ...receptionMe, permissions: ["patients.read", "branches.read", "chart.read"] };

async function openChart() {
  renderApp("/patients/7");
  await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.chart"] }));
}

describe("dental chart", () => {
  it("draws the right jaw from the crop and mirrors the left jaw in code", async () => {
    server.use(...base(doctorMe), http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())));
    await openChart();
    const right = await screen.findByTestId("tooth-16");
    const rightImg = right.querySelector("img")!;
    expect(rightImg.getAttribute("src")).toBe("/teeth/perm/16-side.png");
    expect(rightImg.style.transform).toBe("");
    const left = screen.getByTestId("tooth-26");
    const leftImg = left.querySelector("img")!;
    expect(leftImg.getAttribute("src")).toBe("/teeth/perm/16-side.png");
    expect(leftImg.style.transform).toBe("scaleX(-1)");
    // the lower jaw uses the lower-right crops, mirrored for the lower-left
    expect(screen.getByTestId("tooth-46").querySelector("img")!.getAttribute("src")).toBe("/teeth/perm/46-side.png");
    expect(screen.getByTestId("tooth-36").querySelector("img")!.getAttribute("src")).toBe("/teeth/perm/46-side.png");
  });

  it("records a procedure by clicking the tooth, with no form", async () => {
    let body: Record<string, unknown> | null = null;
    server.use(
      ...base(doctorMe),
      http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())),
      http.post("/api/v1/patients/7/chart/entries/", async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 1, dentition: "permanent", tooth: "16", procedure_type: types[0], surface: "whole", status: "planned", doctor: { id: 4, name: "د. أحمد سمير" }, note: "", created_at: "2026-12-04T10:00:00Z" }, { status: 201 });
      }),
    );
    await openChart();
    await userEvent.click(await screen.findByTestId("tooth-16"));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toEqual({ dentition: "permanent", tooth: "16", procedure_type: 1, status: "planned" });
  });

  it("charts from a visit: the entry carries the appointment and the chart names it", async () => {
    let body: Record<string, unknown> | null = null;
    const visit = {
      id: 55, status: "arrived", reason: "كشف", notes: "",
      doctor: { id: 4, full_name: "د. أحمد سمير" }, branch: { id: 1, code: "MI" },
      patient: { id: 7, full_name: patient.full_name, file_number: patient.file_number, phone: patient.phone },
      start: "2026-12-05T14:30:00Z", end: "2026-12-05T15:00:00Z",
    };
    // A doctor who works the calendar holds appointments.read, so the chart can name the visit.
    const calendarDoctorMe = { ...doctorMe, permissions: [...doctorMe.permissions, "appointments.read"] };
    server.use(
      ...base(calendarDoctorMe),
      http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())),
      http.get("/api/v1/patients/7/appointments/", () => HttpResponse.json({ count: 1, limit: 50, results: [visit] })),
      http.post("/api/v1/patients/7/chart/entries/", async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 1, dentition: "permanent", tooth: "16", procedure_type: types[0], surface: "whole", status: "planned", doctor: { id: 4, name: "د. أحمد سمير" }, note: "", created_at: "2026-12-05T14:31:00Z" }, { status: 201 });
      }),
    );
    renderApp("/patients/7?tab=chart&appointment=55");
    await userEvent.click(await screen.findByTestId("tooth-16"));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toEqual({ dentition: "permanent", tooth: "16", procedure_type: 1, status: "planned", appointment: 55 });
    const note = await screen.findByTestId("visit-note");
    expect(note.textContent).toContain("د. أحمد سمير");
    // The date reads as words in the day-first direction, the time as a clock with its own run.
    expect(note.querySelector(".date")?.textContent).toBe("5 ديسمبر 2026");
    expect(note.querySelector(".num")?.textContent).toBe("4:30 PM");
  });

  it("a repeat of the same procedure on the same tooth asks before it writes anything", async () => {
    const insured = { ...patient, payer_type: "corporate", company_name: "شركة النيل", coverage_percent: "80.00" };
    const posts: Record<string, unknown>[] = [];
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(doctorMe)),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(insured)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })),
      http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())),
      http.get("/api/v1/patients/7/chart/prior-approval/", () =>
        HttpResponse.json({ found: true, status: "approved", decided_on: "2026-09-14", entry: 3, company: "شركة النيل" }),
      ),
      http.post("/api/v1/patients/7/chart/entries/", async ({ request }) => {
        posts.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({ id: 9, dentition: "permanent", tooth: "16", procedure_type: types[0], surface: "whole", status: "planned", doctor: { id: 4, name: "د. أحمد سمير" }, note: "", created_at: "2026-12-05T14:31:00Z" }, { status: 201 });
      }),
    );
    renderApp("/patients/7?tab=chart");
    await userEvent.click(await screen.findByTestId("tooth-16"));

    const block = await screen.findByRole("dialog");
    // The doctor is shown the earlier approval's date, in words, before anything is written.
    expect(block.textContent).toContain("14 سبتمبر 2026");
    expect(posts).toHaveLength(0);

    await userEvent.click(screen.getByTestId("repeat-cancel"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts).toHaveLength(0); // cancelling records nothing at all

    await userEvent.click(screen.getByTestId("tooth-16"));
    await userEvent.click(await screen.findByTestId("repeat-approve"));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({ tooth: "16", procedure_type: 1, ask_approval: true });
  });

  it("mirrors the completed fill with the tooth on the left jaw", async () => {
    const completed = (tooth: string) => ({ id: Number(tooth), dentition: "permanent", tooth, procedure_type: types[0], surface: "whole", status: "completed", doctor: { id: 4, name: "د. أحمد سمير" }, note: "", created_at: "2026-12-04T10:00:00Z" });
    server.use(...base(doctorMe), http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart([completed("16"), completed("26")]))));
    await openChart();
    await screen.findByTestId("tooth-26");
    const fill = (id: string) => screen.getByTestId(`tooth-${id}`).querySelector(".tooth__fill") as HTMLElement;
    expect(fill("16").style.transform).toBe("");
    expect(fill("26").style.transform).toBe("scaleX(-1)");
    expect(fill("26").style.background || fill("26").style.backgroundColor).toBeTruthy();
  });

  it("links a new entry to the chosen proposed plan", async () => {
    let body: Record<string, unknown> | null = null;
    const meWithPlans = { ...doctorMe, permissions: [...doctorMe.permissions, "plans.read"] };
    const planRow = (id: number, title: string, status: string) => ({ id, title, status, note: "", doctor: null, accepted_at: null, accepted_by: null, created_at: "2026-12-04T09:00:00Z", entries: [], summary: { count: 0, teeth: [], types: [] } });
    server.use(
      ...base(meWithPlans),
      http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())),
      http.get("/api/v1/patients/7/plans/", () => HttpResponse.json({ count: 2, results: [planRow(5, "خطة أ", "proposed"), planRow(6, "خطة مقبولة", "accepted")] })),
      http.post("/api/v1/patients/7/chart/entries/", async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 9, dentition: "permanent", tooth: "16", procedure_type: types[0], surface: "whole", status: "planned", doctor: null, note: "", created_at: "2026-12-04T10:00:00Z" }, { status: 201 });
      }),
    );
    await openChart();
    const picker = await screen.findByLabelText(ar["pt.chart.plan"]);
    expect(within(picker).queryByText("خطة مقبولة")).not.toBeInTheDocument();
    await userEvent.selectOptions(picker, "5");
    await userEvent.click(await screen.findByTestId("tooth-16"));
    await waitFor(() => expect(body).toMatchObject({ plan: 5, tooth: "16" }));
  });

  it("offers completed to a chart.complete holder, and to nobody else", async () => {
    server.use(...base(doctorMe), http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())));
    await openChart();
    expect(await screen.findByRole("option", { name: ar["chart.status.completed"] })).toBeInTheDocument();
  });

  it("is read only without chart.write", async () => {
    server.use(...base(readerMe), http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())));
    await openChart();
    expect(await screen.findByText(ar["pt.chart.readonly"])).toBeInTheDocument();
    expect(screen.getByTestId("tooth-16")).toBeDisabled();
    expect(screen.queryByRole("option", { name: ar["chart.status.completed"] })).not.toBeInTheDocument();
  });

  it("denies the tab without chart.read", async () => {
    let called = false;
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, permissions: ["patients.read", "branches.read"] })),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })),
      http.get("/api/v1/patients/7/chart/", () => { called = true; return HttpResponse.json(chart()); }),
    );
    await openChart();
    expect(await screen.findByText(ar["pt.chart.denied"])).toBeInTheDocument();
    expect(called).toBe(false);
  });
});

describe("treatment plans", () => {
  const plansMe = { ...receptionMe, permissions: ["patients.read", "branches.read", "plans.read", "plans.accept"] };
  const p = (id: number, title: string, status: string) => ({
    id, title, status, note: "", doctor: { id: 4, name: "د. أحمد سمير" }, accepted_at: null, accepted_by: null,
    created_at: "2026-12-04T09:00:00Z", entries: [],
    summary: { count: id, teeth: ["16"], types: ["كمبوزيت كلاس 1"] },
  });

  async function openPlans() {
    renderApp("/patients/7");
    await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.plan"] }));
  }

  it("compares the proposed plans and records the patient's consent", async () => {
    let accepted: number | null = null;
    server.use(
      ...base(plansMe),
      http.get("/api/v1/patients/7/plans/", () => HttpResponse.json({ count: 2, results: [p(1, "خطة أ", "proposed"), p(2, "خطة ب", "proposed")] })),
      http.post("/api/v1/plans/1/accept/", () => { accepted = 1; return HttpResponse.json({ ...p(1, "خطة أ", "accepted"), accepted_by: { id: 9, name: "منى" } }); }),
    );
    await openPlans();
    expect(await screen.findByTestId("plan-compare")).toBeInTheDocument();
    expect(screen.getAllByText("خطة أ").length).toBeGreaterThan(0);
    expect(screen.getAllByText("خطة ب").length).toBeGreaterThan(0);
    await userEvent.click(screen.getAllByRole("button", { name: ar["pt.plan.accept"] })[0]!);
    await waitFor(() => expect(accepted).toBe(1));
  });

  it("asks before replacing the plan already accepted", async () => {
    let accepted: number | null = null;
    const plansWithOneAccepted = { count: 2, results: [p(1, "خطة مقبولة", "accepted"), p(2, "خطة ب", "proposed")] };
    server.use(
      ...base(plansMe),
      http.get("/api/v1/patients/7/plans/", () => HttpResponse.json(plansWithOneAccepted)),
      http.post("/api/v1/plans/2/accept/", () => { accepted = 2; return HttpResponse.json({ ...p(2, "خطة ب", "accepted") }); }),
    );
    await openPlans();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.plan.accept"] }));
    expect(await screen.findByText(ar["pt.plan.confirm_replace"])).toBeInTheDocument();
    expect(accepted).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: ar["pt.plan.confirm_yes"] }));
    await waitFor(() => expect(accepted).toBe(2));
  });

  it("lets the doctor write a new plan", async () => {
    let body: Record<string, unknown> | null = null;
    const doctorPlans = { ...doctorMe, permissions: [...doctorMe.permissions, "plans.read", "plans.write"] };
    server.use(
      ...base(doctorPlans),
      http.get("/api/v1/patients/7/plans/", () => HttpResponse.json({ count: 0, results: [] })),
      http.post("/api/v1/patients/7/plans/", async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(p(3, "خطة جديدة", "proposed"), { status: 201 });
      }),
    );
    await openPlans();
    await userEvent.type(await screen.findByLabelText(ar["pt.plan.new"]), "خطة جديدة");
    await userEvent.click(screen.getByRole("button", { name: ar["pt.plan.create"] }));
    await waitFor(() => expect(body).toEqual({ title: "خطة جديدة" }));
  });

  it("denies the tab without plans.read", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, permissions: ["patients.read", "branches.read"] })),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })),
    );
    await openPlans();
    expect(await screen.findByText(ar["pt.plan.denied"])).toBeInTheDocument();
  });
});

describe("the money on a chart row", () => {
  const row = (id: number, tooth: string, surface: string, money: unknown) => ({
    id, dentition: "permanent", tooth, procedure_type: types[0], surface, status: "planned",
    doctor: { id: 4, name: "د. أحمد سمير" }, note: "", created_at: "2026-12-04T10:00:00Z",
    claim_status: money ? "approved" : "none", claim_band: money ? "full" : "none", money,
  });

  it("prints each figure in its own column, and a dash in each when there is no price", async () => {
    server.use(
      ...base(doctorMe),
      http.get("/api/v1/patients/7/chart/", () =>
        HttpResponse.json(
          chart([
            row(1, "16", "whole", { total: "2,500.00", company: "2,500.00", patient: "0.00" }),
            row(2, "26", "", null),
            row(3, "36", "whole", { total: "850.00", company: null, patient: "850.00" }),
          ]),
        ),
      ),
    );
    await openChart();
    const rows = await screen.findAllByRole("row");
    const cells = (tooth: string) => {
      const found = rows.find((r) => within(r).queryAllByRole("cell")[1]?.textContent === tooth);
      expect(found).toBeTruthy();
      return within(found!).getAllByRole("cell");
    };

    // act, tooth, procedure, surface, amount, company, patient, status, doctor, claim, actions
    const priced = cells("16");
    expect(priced[3]?.textContent).toBe("whole");
    expect(priced[4]?.textContent).toBe("2,500.00");
    expect(priced[5]?.textContent).toBe("2,500.00");
    expect(priced[6]?.textContent).toBe("0.00");

    // A procedure nobody has priced answers a dash in each of the three columns, never 0.00: an
    // unpriced row and a row priced at zero are different things.
    // A cash patient has a price and pays it; only the company's share is a dash.
    const cash = cells("36");
    expect(cash[4]?.textContent).toBe("850.00");
    expect(cash[5]?.textContent).toBe("—");
    expect(cash[6]?.textContent).toBe("850.00");

    const unpriced = cells("26");
    expect(unpriced[3]?.textContent).toBe("—");
    expect(unpriced[4]?.textContent).toBe("—");
    expect(unpriced[5]?.textContent).toBe("—");
    expect(unpriced[6]?.textContent).toBe("—");
  });

  it("gives every column one header cell, one <col> and one cell per row, so no row can shift", async () => {
    // The bug this pins: the figures carried `.num`, which is an inline-block token (base.css), and
    // on a <td> that lifts the cell out of the table's grid. Every column after the first money
    // column shifted one place, so المبلغ's header sat over a 333px column while its own figure was
    // an 84px inline block (Youssef, 8 Dec). The counts are compared, never written as numbers, so a
    // column added to one side and not the other fails here.
    server.use(
      ...base(doctorMe),
      http.get("/api/v1/patients/7/chart/", () =>
        HttpResponse.json(
          chart([
            row(1, "16", "whole", { total: "2,500.00", company: "2,500.00", patient: "0.00" }),
            row(2, "26", "", null),
            row(3, "36", "whole", { total: "850.00", company: null, patient: "850.00" }),
          ]),
        ),
      ),
    );
    await openChart();
    const table = (await screen.findAllByRole("table")).find((t) => t.classList.contains("chart-entries"));
    expect(table).toBeTruthy();
    const head = table!.querySelectorAll("thead th");
    const body = [...table!.querySelectorAll("tbody tr")];
    expect(head.length).toBeGreaterThan(0);
    expect(body.length).toBe(3);
    for (const tr of body) expect(tr.querySelectorAll("td")).toHaveLength(head.length);
    // A column with no <col> is a column the fixed layout would size by guess.
    expect(table!.querySelectorAll("colgroup col")).toHaveLength(head.length);
    // `.num` on a cell takes the cell out of the grid; the figure is a span inside the cell.
    expect(table!.querySelectorAll("td.num, th.num")).toHaveLength(0);
  });
});

describe("the buttons that act on a recorded procedure", () => {
  const row = (id: number, tooth: string, status: string, extra: Record<string, unknown> = {}) => ({
    id, dentition: "permanent", tooth, procedure_type: types[0], surface: "whole", status,
    doctor: { id: 4, name: "د. أحمد سمير" }, note: "", created_at: "2026-12-08T10:00:00Z",
    claim_status: "none", claim_band: "none", money: null, ...extra,
  });
  // A branch manager: chart.write and chart.uncomplete, and deliberately no chart.complete.
  const managerMe = {
    ...receptionMe,
    role: { ...receptionMe.role, code: "branch_manager" },
    permissions: ["patients.read", "branches.read", "chart.read", "chart.write", "chart.uncomplete"],
  };
  const one = (r: unknown) => http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart([r])));

  it("finishes a planned procedure for a chart.complete holder", async () => {
    let body: unknown = null;
    server.use(
      ...base(doctorMe),
      one(row(5, "16", "planned")),
      http.patch("/api/v1/chart/entries/5/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(row(5, "16", "completed"));
      }),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.complete"] }));
    await waitFor(() => expect(body).toEqual({ status: "completed", reason: "" }));
  });

  it("offers no complete button to someone without chart.complete", async () => {
    server.use(...base(managerMe), one(row(5, "16", "planned")));
    await openChart();
    // The manager holds chart.uncomplete, so the delete button is the proof the row has drawn.
    await screen.findByRole("button", { name: ar["pt.chart.delete"] });
    expect(screen.queryByRole("button", { name: ar["pt.chart.complete"] })).not.toBeInTheDocument();
    // And no revert either: a planned procedure has nothing to take back.
    expect(screen.queryByRole("button", { name: ar["pt.chart.revert"] })).not.toBeInTheDocument();
  });

  it("says why complete is unavailable while the company's answer is out", async () => {
    server.use(
      ...base(doctorMe),
      one(row(5, "16", "planned", { claim_status: "requested", claim_band: "requested" })),
    );
    await openChart();
    const button = await screen.findByRole("button", { name: ar["pt.chart.complete"] });
    expect(button).toBeDisabled();
    expect(button.getAttribute("title")).toBe(ar["pt.chart.complete_waiting"]);
  });

  it("takes a completion back in one press when the row is the patient's own money", async () => {
    // Youssef, 8 Dec: a wrong tooth is fixed from the row, not through a form. Nothing is billed on
    // this row, so one press is the whole act.
    let body: unknown = null;
    server.use(
      ...base(managerMe),
      one(row(5, "16", "completed")),
      http.patch("/api/v1/chart/entries/5/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(row(5, "16", "planned"));
      }),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.revert"] }));
    await waitFor(() => expect(body).toEqual({ status: "planned", reason: "" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("asks for a reason when the row carries company money, and will not send without one", async () => {
    let body: unknown = null;
    server.use(
      ...base(managerMe),
      one(row(5, "16", "completed", { company_money: true })),
      http.patch("/api/v1/chart/entries/5/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(row(5, "16", "planned"));
      }),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.revert"] }));
    const dialog = await screen.findByRole("dialog", { name: ar["pt.chart.revert_title"] });
    expect(dialog.textContent).toContain("كمبوزيت كلاس 1");
    expect(dialog.textContent).toContain("16");
    await userEvent.click(within(dialog).getByRole("button", { name: ar["pt.chart.revert_confirm"] }));
    expect(await within(dialog).findByText(ar["undo.err.reason"])).toBeInTheDocument();
    expect(body).toBeNull();
    await userEvent.type(
      within(dialog).getByLabelText(ar["pt.chart.revert_reason"]),
      "الشركة رجعت بعد الإكمال",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: ar["pt.chart.revert_confirm"] }));
    await waitFor(() =>
      expect(body).toEqual({ status: "planned", reason: "الشركة رجعت بعد الإكمال" }),
    );
  });

  it("asks for the reason when the press is the undo path's, not the row's figure", async () => {
    // An adjustment-only row: its share is not in the figure the screen reads, so the press goes out
    // reasonless and the undo path answers undo_reason_required. The desk gets the dialog with
    // somewhere to type, not a message and a dead end (reviewer, 8 Dec).
    let calls = 0;
    server.use(
      ...base(managerMe),
      one(row(5, "16", "completed")),
      http.patch("/api/v1/chart/entries/5/", async ({ request }) => {
        calls += 1;
        const body = (await request.json()) as { reason?: string };
        if (!body.reason) {
          return HttpResponse.json(
            { error: { code: "undo_reason_required", message: "x", field_errors: {} } },
            { status: 400 },
          );
        }
        return HttpResponse.json(row(5, "16", "planned"));
      }),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.revert"] }));
    const dialog = await screen.findByRole("dialog", { name: ar["pt.chart.revert_title"] });
    await userEvent.type(
      within(dialog).getByLabelText(ar["pt.chart.revert_reason"]),
      "الشركة رجعت بعد الإكمال",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: ar["pt.chart.revert_confirm"] }));
    await waitFor(() => expect(calls).toBe(2));
  });

  it("shows the server's route for this role when the row carries company money", async () => {
    // The refusal names the route the reader actually has, so it is the server's sentence that
    // must reach the dialog - one fixed sentence here told the accountant to file a request he
    // cannot file (Youssef, 8 Dec).
    const refusal =
      "الإجراء عليه حصة شركة. ابعت طلب تراجع عن الإكمال، والطلب بيتعتمد من اللي معاه اعتماد التراجع.";
    server.use(
      ...base(managerMe),
      one(row(5, "16", "completed", { company_money: true })),
      http.patch("/api/v1/chart/entries/5/", () =>
        HttpResponse.json(
          { error: { code: "entry_company_share", message: refusal, field_errors: {} } },
          { status: 409 },
        ),
      ),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.revert"] }));
    const dialog = await screen.findByRole("dialog", { name: ar["pt.chart.revert_title"] });
    await userEvent.type(within(dialog).getByLabelText(ar["pt.chart.revert_reason"]), "السن الغلط");
    await userEvent.click(within(dialog).getByRole("button", { name: ar["pt.chart.revert_confirm"] }));
    expect(await within(dialog).findByText(refusal)).toBeInTheDocument();
  });

  it("tells the request door the undo is the company reviewer's approval", async () => {
    // Reviewer, 8 Dec: on the request door the direct-door line ("file an undo request") is the
    // sentence the reader just acted on, and no request is written from there at all. The server
    // gives this door its own line, and the desk must see that one rather than a generic failure.
    const waiting =
      "الإجراء عليه حصة شركة. مش هينفع تطلب تراجعه من هنا: التراجع بيتعمل بواسطة مراجع الشركات (اعتماد الشركات) من سطر الإجراء نفسه.";
    const requester = { ...managerMe, permissions: [...managerMe.permissions, "chart.undo_request"] };
    server.use(
      ...base(requester),
      one(row(5, "16", "completed", { company_money: true })),
      http.post("/api/v1/chart/entries/5/undo/", () =>
        HttpResponse.json(
          { error: { code: "entry_company_share", message: waiting, field_errors: {} } },
          { status: 409 },
        ),
      ),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.undo"] }));
    await userEvent.type(screen.getByLabelText(ar["pt.chart.undo_reason"]), "السن الغلط");
    await userEvent.click(screen.getByRole("button", { name: ar["pt.chart.undo_send"] }));
    expect(await screen.findByText(waiting)).toBeInTheDocument();
    expect(screen.queryByText(ar["common.generic_error"])).not.toBeInTheDocument();
    expect(screen.queryByText(/ابعت طلب تراجع/)).not.toBeInTheDocument();
  });

  it("gives the delete to a chart.complete holder who holds no chart.uncomplete", async () => {
    // The doctor's row: they finish a procedure and can take it off, and the revert is not theirs.
    server.use(...base(doctorMe), one(row(5, "16", "planned")));
    await openChart();
    await screen.findByRole("button", { name: ar["pt.chart.delete"] });
    expect(screen.queryByRole("button", { name: ar["pt.chart.revert"] })).not.toBeInTheDocument();
  });

  it("gives the accountant the whole row, which is what Youssef asked for at 07:53", async () => {
    const accountantMe = {
      ...receptionMe,
      role: { ...receptionMe.role, code: "accountant" },
      permissions: [
        "patients.read",
        "branches.read",
        "chart.read",
        "chart.write",
        "chart.complete",
        "chart.uncomplete",
      ],
    };
    server.use(...base(accountantMe), one(row(5, "16", "completed")));
    await openChart();
    await screen.findByRole("button", { name: ar["pt.chart.revert"] });
    await screen.findByRole("button", { name: ar["pt.chart.delete"] });
  });

  it("hides every act button from a reader who may not take a procedure back", async () => {
    server.use(...base(readerMe), one(row(5, "16", "completed")));
    await openChart();
    await screen.findAllByText("كمبوزيت كلاس 1");
    expect(screen.queryByRole("button", { name: ar["pt.chart.revert"] })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: ar["pt.chart.delete"] })).not.toBeInTheDocument();
  });

  it("asks before deleting, and names the procedure, the tooth and the reason", async () => {
    let body: unknown = null;
    server.use(
      ...base(managerMe),
      one(row(5, "16", "planned")),
      http.delete("/api/v1/chart/entries/5/", async ({ request }) => {
        body = await request.json();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.delete"] }));
    const dialog = await screen.findByRole("dialog", { name: ar["pt.chart.delete_title"] });
    expect(dialog.textContent).toContain("كمبوزيت كلاس 1");
    expect(dialog.textContent).toContain("16");
    expect(dialog.textContent).toContain(ar["pt.chart.delete_keeps"]);
    // Nothing is written until the question is answered.
    expect(body).toBeNull();
    await userEvent.type(
      within(dialog).getByLabelText(ar["pt.chart.delete_reason"]),
      "اتسجلت على السن الغلط",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: ar["pt.chart.delete_confirm"] }));
    await waitFor(() => expect(body).toEqual({ reason: "اتسجلت على السن الغلط" }));
  });

  it("refuses to delete with no reason, because the log cannot explain it later", async () => {
    let deleted = false;
    server.use(
      ...base(managerMe),
      one(row(5, "16", "planned")),
      http.delete("/api/v1/chart/entries/5/", () => {
        deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.delete"] }));
    const dialog = await screen.findByRole("dialog", { name: ar["pt.chart.delete_title"] });
    await userEvent.click(within(dialog).getByRole("button", { name: ar["pt.chart.delete_confirm"] }));
    expect(await within(dialog).findByText(ar["pt.chart.err.reason"])).toBeInTheDocument();
    expect(deleted).toBe(false);
  });

  it("keeps the refusal in the dialog when the procedure is on a bill", async () => {
    server.use(
      ...base(managerMe),
      one(row(5, "16", "planned")),
      http.delete("/api/v1/chart/entries/5/", () =>
        HttpResponse.json(
          { error: { code: "entry_invoiced", message: "x", field_errors: {} } },
          { status: 409 },
        ),
      ),
    );
    await openChart();
    await userEvent.click(await screen.findByRole("button", { name: ar["pt.chart.delete"] }));
    const dialog = await screen.findByRole("dialog", { name: ar["pt.chart.delete_title"] });
    await userEvent.type(
      within(dialog).getByLabelText(ar["pt.chart.delete_reason"]),
      "اتسجلت على السن الغلط",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: ar["pt.chart.delete_confirm"] }));
    expect(await within(dialog).findByText(ar["pt.chart.err.invoiced"])).toBeInTheDocument();
  });
});
