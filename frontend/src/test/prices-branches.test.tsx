import { beforeEach } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { cairoToday } from "../features/appointments/time";
import { isoToDmy } from "../features/patients/validation";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const owner = {
  ...receptionMe,
  employee_id: "EMP-9001",
  permissions: ["branches.read", "branches.manage", "pricing.read", "pricing.manage"],
};
const accountant = {
  ...receptionMe,
  permissions: ["pricing.read", "branches.read"],
};
const procedureTypes = {
  types: [
    { id: 5, code: "root_canal", name_ar: "علاج لب", color: "#D97706", sort: 4, xray_note: true },
    { id: 6, code: "crown", name_ar: "تركيبات زيركون", color: "#7C3AED", sort: 5, xray_note: false },
  ],
};

const signedIn = (me: typeof receptionMe) =>
  http.get("/api/v1/auth/me/", () => HttpResponse.json(me));

const book = {
  branch: { id: 1, code: "MI", name_ar: "ميامي" },
  grades: [
    { code: "specialist", name_ar: "أخصائي" },
    { code: "consultant", name_ar: "استشاري" },
  ],
  rows: [
    {
      procedure: 1,
      code: "FILL",
      name_ar: "حشو",
      category: "عام",
      is_active: true,
      grade: "specialist",
      amount: "850.00",
      effective_from: "2026-01-01",
      source: "branch",
      pending: null,
    },
    {
      procedure: 2,
      code: "RCT",
      name_ar: "علاج عصب",
      category: "لب",
      is_active: true,
      grade: "specialist",
      amount: "5000.00",
      effective_from: "2026-01-01",
      source: "center",
      pending: {
        amount: "5500.00",
        effective_from: "2027-01-01",
        source: "branch",
      },
    },
    {
      procedure: 3,
      code: "IMP",
      name_ar: "زرعة",
      category: "زراعة",
      is_active: true,
      grade: "specialist",
      amount: null,
      effective_from: null,
      source: null,
      pending: null,
    },
  ],
};

beforeEach(() => {
  server.use(http.get("/api/v1/chart/procedure-types/", () => HttpResponse.json(procedureTypes)));
});

describe("Settings > Prices", () => {
  it("shows each price with where it came from, and a queued change under it", async () => {
    server.use(
      signedIn(owner),
      http.get("/api/v1/billing/prices/", () => HttpResponse.json(book)),
    );
    renderApp("/settings/prices");

    expect(await screen.findByText("حشو")).toBeInTheDocument();
    const fill = screen.getByText("حشو").closest("tr") as HTMLElement;
    expect(within(fill).getByText("850.00")).toBeInTheDocument();
    expect(within(fill).getByText(ar["pr.src.branch"])).toBeInTheDocument();

    const root = screen.getByText("علاج عصب").closest("tr") as HTMLElement;
    expect(within(root).getByText("5,000.00")).toBeInTheDocument();
    expect(within(root).getByText(ar["pr.src.center"])).toBeInTheDocument();
    // The change dated 2027 is not in force yet, so it sits under today's price.
    expect(within(root).getByText(/من/)).toHaveTextContent("5,500.00");
    expect(within(root).getByText(/من/)).toHaveTextContent("1 يناير 2027");
    // The queued line says where its number will come from, like the price in force does.
    expect(within(root).getByText(/من/)).toHaveTextContent(ar["pr.src.branch"]);

    const implant = screen.getByText("زرعة").closest("tr") as HTMLElement;
    expect(within(implant).getByText(ar["pr.no_price"])).toBeInTheDocument();
  });

  it("says so when the branch has no prices yet", async () => {
    server.use(
      signedIn(owner),
      http.get("/api/v1/billing/prices/", () => HttpResponse.json({ ...book, rows: [] })),
    );
    renderApp("/settings/prices");
    expect(await screen.findByText(ar["pr.empty"])).toBeInTheDocument();
  });

  it("shows the error and offers a retry when the list fails", async () => {
    server.use(
      signedIn(owner),
      http.get("/api/v1/billing/prices/", () =>
        HttpResponse.json(
          {
            error: {
              code: "server_error",
              message: "x",
              field_errors: {},
              trace_id: "tr-1",
            },
          },
          { status: 500 },
        ),
      ),
    );
    renderApp("/settings/prices");
    expect(await screen.findByText(ar["pr.error"])).toBeInTheDocument();
    expect(screen.getByRole("button", { name: ar["common.retry"] })).toBeInTheDocument();
  });

  it("writes a change as a new dated price, never an edit of the old one", async () => {
    const bodies: Record<string, unknown>[] = [];
    server.use(
      signedIn(owner),
      http.get("/api/v1/billing/prices/", () => HttpResponse.json(book)),
      http.post("/api/v1/billing/prices/", async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({ id: 9 }, { status: 201 });
      }),
    );
    renderApp("/settings/prices");
    const fill = (await screen.findByText("حشو")).closest("tr") as HTMLElement;
    await userEvent.click(within(fill).getByRole("button", { name: ar["pr.change"] }));
    const amount = screen.getByLabelText(ar["pr.amount"]);
    await userEvent.clear(amount);
    await userEvent.type(amount, "900");
    // The effective date starts at today, so the owner only types a date when it is later.
    expect(screen.getByLabelText(ar["pr.from"])).toHaveValue(isoToDmy(cairoToday()));
    await userEvent.click(screen.getByRole("button", { name: ar["pr.save"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toEqual({
      procedure: 1,
      branch: 1,
      grade: "specialist",
      amount: "900.00",
      effective_from: cairoToday(),
    });
  });

  it("refuses a bad amount before it reaches the server", async () => {
    const bodies: unknown[] = [];
    server.use(
      signedIn(owner),
      http.get("/api/v1/billing/prices/", () => HttpResponse.json(book)),
      http.post("/api/v1/billing/prices/", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json({ id: 9 }, { status: 201 });
      }),
    );
    renderApp("/settings/prices");
    const fill = (await screen.findByText("حشو")).closest("tr") as HTMLElement;
    await userEvent.click(within(fill).getByRole("button", { name: ar["pr.change"] }));
    const amount = screen.getByLabelText(ar["pr.amount"]);
    await userEvent.clear(amount);
    await userEvent.type(amount, "8.5.0");
    await userEvent.click(screen.getByRole("button", { name: ar["pr.save"] }));
    expect(await screen.findByText(ar["pr.err.amount"])).toBeInTheDocument();
    expect(bodies).toHaveLength(0);
  });

  it("gives an unpriced row its own action, and prices it through the same form", async () => {
    const bodies: Record<string, unknown>[] = [];
    server.use(
      signedIn(owner),
      http.get("/api/v1/billing/prices/", () => HttpResponse.json(book)),
      http.post("/api/v1/billing/prices/", async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({ id: 12 }, { status: 201 });
      }),
    );
    renderApp("/settings/prices");
    const implant = (await screen.findByText("زرعة")).closest("tr") as HTMLElement;
    expect(within(implant).queryByRole("button", { name: ar["pr.change"] })).toBeNull();
    await userEvent.click(within(implant).getByRole("button", { name: ar["pr.set_price"] }));
    // The amount starts empty: there is nothing to change, the owner is setting it.
    expect(screen.getByLabelText(ar["pr.amount"])).toHaveValue("");
    expect(screen.getByLabelText(ar["pr.from"])).toHaveValue(isoToDmy(cairoToday()));
    await userEvent.type(screen.getByLabelText(ar["pr.amount"]), "4000");
    await userEvent.click(screen.getByRole("button", { name: ar["pr.save"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toEqual({
      procedure: 3,
      branch: 1,
      grade: "specialist",
      amount: "4000.00",
      effective_from: cairoToday(),
    });
  });

  it("offers no change button to someone who can only read prices", async () => {
    server.use(
      signedIn(accountant),
      http.get("/api/v1/billing/prices/", () => HttpResponse.json(book)),
    );
    renderApp("/settings/prices");
    expect(await screen.findByText("حشو")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: ar["pr.change"] })).toBeNull();
    expect(screen.queryByRole("button", { name: ar["pr.set_price"] })).toBeNull();
    expect(screen.getByText(ar["pr.owner_only"])).toBeInTheDocument();
  });
});

describe("Settings > Branches", () => {
  const branches = [
    {
      id: 1,
      code: "MI",
      name_ar: "ميامي",
      name_en: "Miami",
      address: "شارع ٩، ميامي",
      phone: "+2035551234",
      is_active: true,
    },
    {
      id: 2,
      code: "SM",
      name_ar: "سموحة",
      name_en: "Smouha",
      address: "",
      phone: "",
      is_active: false,
    },
  ];
  const page = () => HttpResponse.json({ results: branches, next: null });

  it("lists the branches with their details and state", async () => {
    server.use(signedIn(owner), http.get("/api/v1/branches/", page));
    renderApp("/settings/branches");
    expect(await screen.findByText("ميامي")).toBeInTheDocument();
    expect(screen.getByText("شارع ٩، ميامي")).toBeInTheDocument();
    // A landline is shown as stored; only +20 mobile numbers get the readable form.
    expect(screen.getByText("+2035551234")).toBeInTheDocument();
    const smouha = screen.getByText("سموحة").closest("tr") as HTMLElement;
    expect(within(smouha).getByText(ar["br.inactive"])).toBeInTheDocument();
  });

  it("asks for a reason and says what stops before a branch is stopped", async () => {
    const bodies: Record<string, unknown>[] = [];
    server.use(
      signedIn(owner),
      http.get("/api/v1/branches/", page),
      http.patch("/api/v1/branches/1/", async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({ ...branches[0], is_active: false });
      }),
    );
    const { container } = renderApp("/settings/branches");
    const edit = (await screen.findAllByRole("button", { name: ar["br.edit"] }))[0] as HTMLElement;
    await userEvent.click(edit);
    await userEvent.click(await screen.findByRole("button", { name: ar["br.deactivate"] }));
    expect(screen.getByText(ar["br.deactivate_confirm"])).toBeInTheDocument();
    // Without a reason nothing is sent.
    await userEvent.click(screen.getByRole("button", { name: ar["br.confirm_stop"] }));
    expect(await screen.findByText(ar["br.err.reason"])).toBeInTheDocument();
    expect(bodies).toHaveLength(0);
    await userEvent.type(
      container.querySelector("#br-reason-1") as HTMLInputElement,
      "الفرع اتقفل",
    );
    await userEvent.click(screen.getByRole("button", { name: ar["br.confirm_stop"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toEqual({ is_active: false, reason: "الفرع اتقفل" });
  });

  it("edits a branch's contact details without touching its code", async () => {
    const bodies: Record<string, unknown>[] = [];
    server.use(
      signedIn(owner),
      http.get("/api/v1/branches/", page),
      http.patch("/api/v1/branches/1/", async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json(branches[0]);
      }),
    );
    const { container } = renderApp("/settings/branches");
    const edit = (await screen.findAllByRole("button", { name: ar["br.edit"] }))[0] as HTMLElement;
    await userEvent.click(edit);
    const address = container.querySelector("#br-address") as HTMLInputElement;
    await userEvent.clear(address);
    await userEvent.type(address, "شارع ١٠، ميامي");
    await userEvent.click(screen.getByRole("button", { name: ar["br.save"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      address: "شارع ١٠، ميامي",
      name_ar: "ميامي",
    });
    expect(bodies[0]).not.toHaveProperty("code");
  });

  it("refuses a code that is not two capital letters when adding a branch", async () => {
    const bodies: unknown[] = [];
    server.use(
      signedIn(owner),
      http.get("/api/v1/branches/", page),
      http.post("/api/v1/branches/", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json({ id: 3 }, { status: 201 });
      }),
    );
    const { container } = renderApp("/settings/branches");
    await userEvent.click(await screen.findByRole("button", { name: ar["br.add"] }));
    await userEvent.type(container.querySelector("#br-name-ar") as HTMLInputElement, "نادي سموحة");
    await userEvent.type(container.querySelector("#br-code") as HTMLInputElement, "m");
    await userEvent.click(screen.getByRole("button", { name: ar["br.save"] }));
    expect(await screen.findByText(ar["br.err.code"])).toBeInTheDocument();
    expect(bodies).toHaveLength(0);
  });

  it("hides the manage controls from a reader without branches.manage", async () => {
    server.use(signedIn(accountant), http.get("/api/v1/branches/", page));
    renderApp("/settings/branches");
    expect(await screen.findByText("ميامي")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: ar["br.add"] })).toBeNull();
    expect(screen.queryByRole("button", { name: ar["br.edit"] })).toBeNull();
    expect(screen.getByText(ar["br.manage_only"])).toBeInTheDocument();
  });
});

describe("Settings > Prices, a row load that fails", () => {
  it("keeps the grade tabs when the filtered rows fail", async () => {
    server.use(
      signedIn(owner),
      http.get("/api/v1/billing/prices/", ({ request }) => {
        const filtered = new URL(request.url).searchParams.get("grade");
        return filtered
          ? HttpResponse.json(
              { error: { code: "server_error", message: "x", field_errors: {}, trace_id: "tr-2" } },
              { status: 500 },
            )
          : HttpResponse.json(book);
      }),
    );
    renderApp("/settings/prices");
    await screen.findByText("حشو");
    await userEvent.click(screen.getByRole("tab", { name: "استشاري" }));
    expect(await screen.findByText(ar["pr.error"])).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "أخصائي" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "استشاري" })).toBeInTheDocument();
  });
});

describe("Settings > Procedure types, the X-ray note", () => {
  it("flips the note with pricing.manage, one flag at a time", async () => {
    let patched: unknown = null;
    server.use(
      signedIn(owner),
      http.get("/api/v1/billing/prices/", () => HttpResponse.json(book)),
      http.patch("/api/v1/chart/procedure-types/6/", async ({ request }) => {
        patched = await request.json();
        return HttpResponse.json({ ...procedureTypes.types[1], xray_note: true });
      }),
    );
    renderApp("/settings/prices");
    await userEvent.click(await screen.findByRole("tab", { name: ar["pr.tab.types"] }));
    const card = (await screen.findByText(ar["pr.types.title"])).closest(".card") as HTMLElement;
    const row = (await within(card).findByText("تركيبات زيركون")).closest("tr") as HTMLElement;
    const box = within(row).getByRole("checkbox");
    expect(box).not.toBeChecked();
    await userEvent.click(box);
    await waitFor(() => expect(patched).toEqual({ xray_note: true }));
  });

  it("shows the note read-only to someone who may read prices but not change them", async () => {
    server.use(
      signedIn(accountant),
      http.get("/api/v1/billing/prices/", () => HttpResponse.json(book)),
    );
    renderApp("/settings/prices");
    await userEvent.click(await screen.findByRole("tab", { name: ar["pr.tab.types"] }));
    const card = (await screen.findByText(ar["pr.types.title"])).closest(".card") as HTMLElement;
    await within(card).findByText("تركيبات زيركون");
    const boxes = within(card).getAllByRole("checkbox");
    expect(boxes.length).toBe(2);
    for (const box of boxes) expect(box).toBeDisabled();
    // and it still says which types need one
    expect(within(card).getByText(ar["pr.types.on"])).toBeInTheDocument();
  });
});
