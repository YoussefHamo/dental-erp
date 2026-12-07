import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { render } from "@testing-library/react";

import { Receipt } from "../features/billing/components/Receipt";
import { CARD_RE, normalizeCard, demographicsPayload, emptyDemographics } from "../features/patients/schema";
import { ar } from "../i18n/ar";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const owner = {
  ...receptionMe, employee_id: "EMP-9001",
  permissions: ["patients.read", "patients.write", "branches.read", "companies.read", "companies.pick", "companies.manage", "companies.prices.manage", "invoices.read"],
};
const reception = { ...receptionMe, permissions: ["patients.read", "patients.write", "branches.read", "companies.pick"] };
const signedIn = (me: typeof receptionMe) => http.get("/api/v1/auth/me/", () => HttpResponse.json(me));
const pickList = [{ id: 3, name: "شركة النيل للتأمين الطبي", is_active: true }, { id: 4, name: "مجموعة الدلتا الصحية", is_active: true }];

describe("card number rules (MONEY-RULES 24)", () => {
  it("normalises like the server and accepts only 4-30 Latin letters, digits and dashes", () => {
    expect(normalizeCard("NC ٢٠٢٦-0042")).toBe("NC2026-0042");
    expect(CARD_RE.test("NC-2026-0042")).toBe(true);
    expect(CARD_RE.test("abc")).toBe(false);
    expect(CARD_RE.test("بطاقة-1234")).toBe(false);
    expect(CARD_RE.test("A".repeat(31))).toBe(false);
  });
  it("sends payer fields as a set, and clears company and card for cash", () => {
    const corp = { ...emptyDemographics, corporate: true, company: "3", medical_card_number: "nc 0042" };
    expect(demographicsPayload(corp)).toMatchObject({ payer_type: "corporate", company: 3, medical_card_number: "nc0042" });
    expect(demographicsPayload({ corporate: false }, emptyDemographics)).toMatchObject({ payer_type: "cash", company: null, medical_card_number: "" });
  });
  it("carries the card's coverage, 100% unless the card says less, and nothing for cash", () => {
    const corp = { ...emptyDemographics, corporate: true, company: "3", medical_card_number: "nc 0042" };
    expect(demographicsPayload(corp)).toMatchObject({ coverage_percent: "100" });
    expect(demographicsPayload({ ...corp, coverage_percent: "80" })).toMatchObject({ coverage_percent: "80" });
    expect(demographicsPayload({ ...corp, coverage_percent: "٨٠" })).toMatchObject({ coverage_percent: "80" });
    expect(demographicsPayload({ corporate: false }, emptyDemographics)).not.toHaveProperty("coverage_percent");
    expect(demographicsPayload({ ...corp, coverage_percent: "120" })).toMatchObject({ coverage_percent: "120" });
  });
});

describe("registration with a company", () => {
  it("shows the checkbox, loads companies only when ticked, then asks for the card", async () => {
    let loads = 0;
    server.use(signedIn(reception), http.get("/api/v1/companies/", () => { loads += 1; return HttpResponse.json(pickList); }));
    renderApp("/patients/new");
    const box = await screen.findByLabelText(ar["patients.payer.corporate"]);
    expect(loads).toBe(0);
    expect(screen.queryByLabelText(new RegExp(ar["patients.payer.card"]))).toBeNull();
    await userEvent.click(box);
    const select = await screen.findByLabelText(new RegExp(ar["patients.payer.company"]));
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(3));
    expect(screen.queryByLabelText(new RegExp(ar["patients.payer.card"]))).toBeNull();
    await userEvent.selectOptions(select, "3");
    expect(await screen.findByLabelText(new RegExp(ar["patients.payer.card"]))).toBeInTheDocument();
  });

  it("refuses a corporate patient without a company and card, and posts them when valid", async () => {
    const bodies: Record<string, unknown>[] = [];
    server.use(signedIn(reception), http.get("/api/v1/companies/", () => HttpResponse.json(pickList)),
      http.post("/api/v1/patients/", async ({ request }) => { bodies.push((await request.json()) as Record<string, unknown>); return HttpResponse.json({ id: 9 }, { status: 201 }); }),
      http.get("/api/v1/patients/9/", () => HttpResponse.json({}, { status: 404 })));
    renderApp("/patients/new");
    await userEvent.type(await screen.findByLabelText(new RegExp(ar["patients.field.full_name"])), "ليلى حسام الدين فؤاد");
    await userEvent.type(screen.getByLabelText(new RegExp("^" + ar["patients.field.phone"])), "0111 222 3334");
    await userEvent.selectOptions(screen.getByLabelText(new RegExp(ar["patients.field.gender"])), "female");
    await userEvent.click(screen.getByLabelText(ar["patients.payer.corporate"]));
    await userEvent.click(screen.getByRole("button", { name: ar["patients.create"] }));
    expect(await screen.findByText(ar["patients.err.company"])).toBeInTheDocument();
    expect(bodies).toHaveLength(0);
    const select = screen.getByLabelText(new RegExp(ar["patients.payer.company"]));
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(3));
    await userEvent.selectOptions(select, "4");
    await userEvent.type(await screen.findByLabelText(new RegExp(ar["patients.payer.card"])), "ab");
    await userEvent.click(screen.getByRole("button", { name: ar["patients.create"] }));
    expect(await screen.findByText(ar["patients.err.card"])).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(new RegExp(ar["patients.payer.card"])), "-0042");
    await userEvent.click(screen.getByRole("button", { name: ar["patients.create"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({ payer_type: "corporate", company: 4, medical_card_number: "ab-0042" });
  });
});

describe("Settings > Companies", () => {
  const full = [{ id: 3, name: "شركة النيل للتأمين الطبي", is_active: true, contract_start: "2026-01-01", contract_end: null, contact: "02 2222 3333" }];
  it("lists companies and its price list, with the add-price form for pricing.manage", async () => {
    server.use(signedIn(owner), http.get("/api/v1/companies/", () => HttpResponse.json(full)),
      http.get("/api/v1/companies/3/prices/", () => HttpResponse.json([{ id: 1, procedure: { id: 1, name_ar: "كشف واستشارة" }, branch: { id: 1, code: "MI" }, grade: "specialist", amount: "120.00", effective_from: "2026-01-01" }])),
      http.get("/api/v1/billing/procedures/", () => HttpResponse.json([{ id: 1, code: "CONS", name_ar: "كشف واستشارة", category: "x", unit_price: null }])));
    renderApp("/settings/companies");
    expect(await screen.findByText(full[0]!.name)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: ar["co.edit"] }));
    expect(await screen.findByText("120.00", { exact: false })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: ar["co.price.add"] })).toBeInTheDocument();
  });
  it("creates a percent company from the kind choice and the percent field", async () => {
    let sent: unknown;
    server.use(signedIn(owner), http.get("/api/v1/companies/", () => HttpResponse.json(full)),
      http.post("/api/v1/companies/", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ id: 9, name: "أكسا", is_active: true, kind: "percent", share_percent: "20.00" }, { status: 201 });
      }));
    renderApp("/settings/companies");
    await userEvent.click(await screen.findByRole("button", { name: ar["co.add"] }));
    await userEvent.type(screen.getByLabelText(new RegExp(ar["co.name"])), "أكسا");
    await userEvent.selectOptions(screen.getByLabelText(ar["co.kind"]), "percent");
    await userEvent.selectOptions(screen.getByLabelText(new RegExp(ar["co.payer_kind"])), "corporate");
    await userEvent.type(screen.getByLabelText(ar["co.share_percent"]), "20");
    await userEvent.click(screen.getByRole("button", { name: ar["co.save"] }));
    await waitFor(() =>
      expect(sent).toMatchObject({ name: "أكسا", kind: "percent", share_percent: "20.00" }),
    );
  });

  it("says a percent company has no price list of its own", async () => {
    const percent = [{ ...full[0]!, kind: "percent", share_percent: "20.00" }];
    server.use(signedIn(owner), http.get("/api/v1/companies/", () => HttpResponse.json(percent)));
    renderApp("/settings/companies");
    await userEvent.click(await screen.findByRole("button", { name: ar["co.edit"] }));
    expect(await screen.findByText(ar["co.percent_no_prices"])).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: ar["co.price.add"] })).toBeNull();
  });

  it("does not say a company has no prices when the price read failed", async () => {
    // One call failed and the card printed "no prices for this company" - a claim about a list it
    // had not read (audit, 7 Dec).
    server.use(signedIn(owner), http.get("/api/v1/companies/", () => HttpResponse.json(full)),
      http.get("/api/v1/companies/3/prices/", () =>
        HttpResponse.json({ error: { code: "server_error", message: "x", field_errors: {}, trace_id: "t" } }, { status: 500 })),
      http.get("/api/v1/billing/procedures/", () => HttpResponse.json([])));
    renderApp("/settings/companies");
    await userEvent.click(await screen.findByRole("button", { name: ar["co.edit"] }));
    expect(await screen.findByText(ar["co.prices_load_error"])).toBeInTheDocument();
    expect(screen.queryByText(ar["co.prices_empty"])).toBeNull();
  });

  it("says the procedure list could not be read instead of leaving the picker empty", async () => {
    // The picker held only the dash, so every submit was refused by the form with no word about why
    // - the same shape as the prices claim, one read further in (audit, 7 Dec).
    server.use(signedIn(owner), http.get("/api/v1/companies/", () => HttpResponse.json(full)),
      http.get("/api/v1/companies/3/prices/", () => HttpResponse.json([])),
      http.get("/api/v1/billing/procedures/", () =>
        HttpResponse.json({ error: { code: "server_error", message: "x", field_errors: {}, trace_id: "t" } }, { status: 500 })));
    renderApp("/settings/companies");
    await userEvent.click(await screen.findByRole("button", { name: ar["co.edit"] }));
    expect(await screen.findByText(ar["co.price.proc_load_error"])).toBeInTheDocument();
    // The form is still on the page; it just says why it cannot be used.
    expect(screen.getByRole("button", { name: ar["co.price.add"] })).toBeInTheDocument();
  });

  it("shows prices read-only without pricing.manage", async () => {
    const acct = { ...owner, permissions: ["companies.read", "companies.pick", "branches.read"] };
    server.use(signedIn(acct), http.get("/api/v1/companies/", () => HttpResponse.json(full)),
      http.get("/api/v1/companies/3/prices/", () => HttpResponse.json([])));
    renderApp("/settings/companies");
    await userEvent.click(await screen.findByRole("button", { name: ar["co.prices"] }));
    expect(await screen.findByText(ar["co.price.owner_only"])).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: ar["co.price.add"] })).toBeNull();
    expect(screen.queryByRole("button", { name: ar["co.add"] })).toBeNull();
  });
  it.each([1280, 390])(
    "asks who the payer is when adding a company, and reads the kind back (%ipx)",
    async (width) => {
      // The server refuses a company that does not say who pays, so the form has to ask before it
      // can save at all - on a wide screen and on a phone (reviewer, 7 Dec).
      const created: Record<string, unknown>[] = [];
      const listed: Record<string, unknown>[] = [...full];
      server.use(
        signedIn(owner),
        http.get("/api/v1/companies/", () => HttpResponse.json(listed)),
        http.post("/api/v1/companies/", async ({ request }) => {
          const body = (await request.json()) as Record<string, unknown>;
          created.push(body);
          const made = {
            id: 9,
            name: body.name,
            is_active: true,
            kind: body.kind,
            payer_kind: body.payer_kind,
          };
          listed.push(made);
          return HttpResponse.json(made, { status: 201 });
        }),
        // Selecting the new company opens its price card, which reads both of these.
        http.get("/api/v1/companies/9/prices/", () => HttpResponse.json([])),
        http.get("/api/v1/billing/procedures/", () => HttpResponse.json([])),
      );
      window.innerWidth = width;
      renderApp("/settings/companies");
      await userEvent.click(await screen.findByRole("button", { name: ar["co.add"] }));
      const payer = screen.getByLabelText(new RegExp(ar["co.payer_kind"]));
      // Nothing is chosen for the desk: the form opens on an empty option, so the choice is deliberate.
      expect(within(payer).getAllByRole("option")).toHaveLength(3);
      expect((payer as HTMLSelectElement).value).toBe("");
      // The same grid as every other field, so the phone rule that makes it one column covers it.
      expect(payer.closest(".pt-form__grid")).not.toBeNull();
      await userEvent.type(screen.getByLabelText(new RegExp(ar["co.name"])), "أكسا");
      // Saving without a kind is refused by the form, before any request goes out.
      await userEvent.click(screen.getByRole("button", { name: ar["co.save"] }));
      expect(await screen.findByText(ar["co.err.payer_kind"])).toBeInTheDocument();
      expect(created).toHaveLength(0);
      await userEvent.selectOptions(payer, "insurance");
      await userEvent.click(screen.getByRole("button", { name: ar["co.save"] }));
      await waitFor(() => expect(created).toHaveLength(1));
      expect(created[0]).toMatchObject({ name: "أكسا", payer_kind: "insurance" });
      // The company comes back from the read and shows the kind it was created with.
      const row = (await screen.findByText("أكسا")).closest("tr");
      expect(row).not.toBeNull();
      expect(
        within(row as HTMLElement).getByText(ar["co.payer_kind.insurance"]),
      ).toBeInTheDocument();
    },
  );
});

describe("receipt payer block", () => {
  const base = {
    clinic: { name_ar: "ع", name_en: "A", branch_ar: "ف", branch_code: "MI" }, title: "إيصال", number: "INV-MI-000002", barcode: "INV-MI-000002",
    status: "issued" as const, printed_for: "2026-12-06T11:24:00Z", patient: { full_name: "ليلى", file_number: "MI-000009" },
    lines: [], gross: "0.00", discount: "0.00", total: "0.00", paid: "0.00", credit: "0.00", remaining: "0.00",
    remaining_after: null, drawer: null, payment: null,
  };
  it("prints company and card for a corporate invoice only", () => {
    const { rerender } = render(<Receipt data={{ ...base, payer: { company: "شركة النيل", medical_card_number: "NC-2026-0042" } }} />);
    expect(screen.getByText("NC-2026-0042")).toBeInTheDocument();
    expect(screen.getByText("شركة النيل")).toBeInTheDocument();
    rerender(<Receipt data={{ ...base, payer: null }} />);
    expect(screen.queryByText(ar["bill.payer_card"])).toBeNull();
  });
});
