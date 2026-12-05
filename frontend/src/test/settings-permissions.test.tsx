import { delay } from "msw";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { MONEY_PERMISSIONS } from "../features/settings/types";
import { renderApp } from "./render";
import { BRANCH, http, HttpResponse, receptionMe, server } from "./server";

const ownerMe = {
  ...receptionMe,
  id: 9,
  employee_id: "EMP-9001",
  full_name: "يوسف محمد",
  role: { code: "owner", name_ar: "مالك", name_en: "Owner", all_branches: true },
  permissions: ["roles.manage", "staff.manage", "branches.read"],
};

const ROLES = [
  {
    id: 1,
    code: "owner",
    name_ar: "مالك",
    name_en: "Owner",
    all_branches: true,
    is_system: true,
    permissions: ["roles.manage", "invoices.read"],
    users_count: 1,
  },
  {
    id: 3,
    code: "doctor",
    name_ar: "دكتور",
    name_en: "Doctor",
    all_branches: false,
    is_system: true,
    permissions: ["patients.read"],
    users_count: 2,
  },
  {
    id: 4,
    code: "reception",
    name_ar: "استقبال",
    name_en: "Reception",
    all_branches: false,
    is_system: true,
    permissions: ["patients.read"],
    users_count: 3,
  },
  {
    id: 7,
    code: "branch_manager",
    name_ar: "مدير فرع",
    name_en: "Branch manager",
    all_branches: true,
    is_system: true,
    permissions: ["patients.read"],
    users_count: 1,
  },
  {
    id: 9,
    code: "lab_coordinator",
    name_ar: "منسق معمل",
    name_en: "Lab coordinator",
    all_branches: false,
    is_system: false,
    permissions: ["patients.read"],
    users_count: 0,
  },
];

const CATALOGUE = {
  modules: [
    {
      module_ar: "المرضى",
      module_en: "Patients",
      permissions: [{ codename: "patients.read", name_ar: "عرض المرضى", name_en: "See patients" }],
    },
    {
      module_ar: "الفواتير",
      module_en: "Invoices",
      permissions: [
        { codename: "invoices.read", name_ar: "عرض الفواتير", name_en: "See invoices" },
        { codename: "invoices.void", name_ar: "إلغاء فاتورة", name_en: "Void an invoice" },
      ],
    },
  ],
};

const STAFF = [
  {
    id: 1,
    employee_id: "EMP-1042",
    full_name: "منى عبد الله",
    role: { id: 4, code: "reception", name_ar: "استقبال", name_en: "Reception" },
    branches: [{ id: 1, code: "MI", name_ar: "ميامي" }],
    overrides: [],
    permissions: ["patients.read"],
  },
];

/** A second person, carrying one saved override of their own, so clearing it is a real change. */
const STAFF_WITH_OVERRIDE = {
  id: 2,
  employee_id: "EMP-2001",
  full_name: "كريم سامي",
  role: { id: 4, code: "reception", name_ar: "استقبال", name_en: "Reception" },
  branches: [{ id: 1, code: "MI", name_ar: "ميامي" }],
  overrides: [{ codename: "invoices.void", effect: "grant" }],
  permissions: ["patients.read", "invoices.void"],
};

const me = (user: typeof ownerMe) => http.get("/api/v1/auth/me/", () => HttpResponse.json(user));

function mockSettings() {
  server.use(
    me(ownerMe),
    http.get("/api/v1/roles/", () => HttpResponse.json(ROLES)),
    http.get("/api/v1/permissions/", () => HttpResponse.json(CATALOGUE)),
    http.get("/api/v1/staff/", () => HttpResponse.json([...STAFF, STAFF_WITH_OVERRIDE])),
    http.get("/api/v1/branches/", () =>
      HttpResponse.json({ results: [BRANCH(1, "MI", "ميامي"), BRANCH(3, "NS", "نادي سموحة")], next: null }),
    ),
    http.get("/api/v1/billing/grades/", () =>
      HttpResponse.json([
        { code: "A", name_ar: "درجة أولى" },
        { code: "B", name_ar: "درجة تانية" },
      ]),
    ),
  );
}

describe("settings → permissions", () => {
  it("lists the roles and the staff with their role and branches", async () => {
    mockSettings();
    renderApp("/settings/permissions");
    expect(
      await screen.findByRole("heading", { name: ar["perm.title"] }),
    ).toBeInTheDocument();
    expect(await screen.findByText("مالك")).toBeInTheDocument();
    const staffRow = (await screen.findByText("منى عبد الله")).closest("tr") as HTMLElement;
    expect(within(staffRow).getByText("استقبال")).toBeInTheDocument();
    expect(within(staffRow).getByText("MI")).toBeInTheDocument();
  });

  it("opens a role with the catalogue grouped by module and warns about a money permission", async () => {
    mockSettings();
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    const receptionRow = (await screen.findByText("استقبال", { selector: "b" })).closest(
      "tr",
    ) as HTMLElement;
    await user.click(within(receptionRow).getByRole("button", { name: ar["perm.edit"] }));
    expect(await screen.findByText("المرضى", { selector: "legend" })).toBeInTheDocument();
    expect(screen.getByText("الفواتير", { selector: "legend" })).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: /إلغاء فاتورة/ }));
    const warn = await screen.findByRole("status");
    expect(warn).toHaveTextContent(ar["perm.money_warning"]);
    expect(warn).toHaveTextContent("إلغاء فاتورة");
  });

  it("saves a role's permission set and branch scope", async () => {
    mockSettings();
    let body: unknown = null;
    server.use(
      http.patch("/api/v1/roles/4/", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(ROLES[1]);
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    const row = (await screen.findByText("استقبال", { selector: "b" })).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.edit"] }));
    await user.click(await screen.findByLabelText("عرض الفواتير"));
    await user.click(screen.getByRole("button", { name: ar["perm.save"] }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toMatchObject({
      name_ar: "استقبال",
      permissions: expect.arrayContaining(["patients.read", "invoices.read"]),
      all_branches: false,
    });
  });

  it("assigns a role and a grant from the staff row", async () => {
    mockSettings();
    const patches: unknown[] = [];
    server.use(
      http.patch("/api/v1/staff/1/", async ({ request }) => {
        patches.push(await request.json());
        return HttpResponse.json(STAFF[0]);
      }),
      http.patch("/api/v1/staff/1/permissions/", async ({ request }) => {
        patches.push(await request.json());
        return HttpResponse.json(STAFF[0]);
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    const row = (await screen.findByText("منى عبد الله")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.edit"] }));
    await user.selectOptions(screen.getByLabelText(ar["perm.role"]), "3");
    await user.click(screen.getByRole("checkbox", { name: "نادي سموحة" }));
    await user.selectOptions(screen.getByLabelText("عرض المرضى"), "deny");
    await user.click(screen.getByRole("button", { name: ar["perm.review"] }));
    await user.click(screen.getByRole("button", { name: ar["perm.confirm_save"] }));
    await waitFor(() => expect(patches).toHaveLength(2));
    expect(patches[0]).toMatchObject({ role: 3, branches: [1, 3] });
    expect(patches[1]).toEqual({ overrides: [{ codename: "patients.read", effect: "deny" }] });
  });

  it("says a role that sees every branch needs none, instead of listing branches", async () => {
    mockSettings();
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    const row = (await screen.findByText("منى عبد الله")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.edit"] }));
    await user.selectOptions(screen.getByLabelText(ar["perm.role"]), "7");
    expect(await screen.findByText(ar["perm.all_branches_staff_warning"])).toBeInTheDocument();
    expect(screen.queryByLabelText("ميامي")).not.toBeInTheDocument();
  });

  it("clears the person's own overrides when the role changes, and says so", async () => {
    mockSettings();
    const patches: unknown[] = [];
    server.use(
      http.patch("/api/v1/staff/2/", async ({ request }) => {
        patches.push(await request.json());
        return HttpResponse.json(STAFF_WITH_OVERRIDE);
      }),
      http.patch("/api/v1/staff/2/permissions/", async ({ request }) => {
        patches.push(await request.json());
        return HttpResponse.json(STAFF_WITH_OVERRIDE);
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    const row = (await screen.findByText("كريم سامي")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.edit"] }));
    const override = screen.getByLabelText(/إلغاء فاتورة/) as HTMLSelectElement;
    expect(override.value).toBe("grant");
    expect(screen.queryByText(ar["perm.overrides_cleared"])).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText(ar["perm.role"]), "3");
    expect(screen.getByText(ar["perm.overrides_cleared"])).toBeInTheDocument();
    expect((screen.getByLabelText(/إلغاء فاتورة/) as HTMLSelectElement).value).toBe("");
    await user.click(screen.getByRole("button", { name: ar["perm.review"] }));
    await user.click(screen.getByRole("button", { name: ar["perm.confirm_save"] }));
    await waitFor(() => expect(patches).toHaveLength(2));
    expect(patches[0]).toMatchObject({ role: 3 });
    expect(patches[1]).toEqual({ overrides: [] });
  });

  it("does not offer the owner role to a member of staff", async () => {
    mockSettings();
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    const row = (await screen.findByText("منى عبد الله")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.edit"] }));
    const select = screen.getByLabelText(ar["perm.role"]) as HTMLSelectElement;
    const labels = Array.from(select.options).map((o) => o.textContent);
    expect(labels).not.toContain("مالك");
    expect(labels).toContain("دكتور");
  });

  it("counts completing a procedure as a money permission", () => {
    expect(MONEY_PERMISSIONS.has("chart.complete")).toBe(true);
  });

  it("waits for the session before it asks for roles and staff", async () => {
    const asked: string[] = [];
    server.use(
      http.get("/api/v1/auth/me/", async () => {
        await delay(120);
        return HttpResponse.json(ownerMe);
      }),
      http.get("/api/v1/roles/", () => {
        asked.push("roles");
        return HttpResponse.json(ROLES);
      }),
      http.get("/api/v1/permissions/", () => {
        asked.push("permissions");
        return HttpResponse.json(CATALOGUE);
      }),
      http.get("/api/v1/staff/", () => {
        asked.push("staff");
        return HttpResponse.json(STAFF);
      }),
      http.get("/api/v1/branches/", () => {
        asked.push("branches");
        return HttpResponse.json({ results: [], next: null });
      }),
    );
    renderApp("/settings/permissions");
    expect(asked).toEqual([]);
    expect(await screen.findByRole("heading", { name: ar["perm.title"] })).toBeInTheDocument();
    await waitFor(() => expect(asked.length).toBeGreaterThan(0));
  });

  it("sends someone with neither roles.manage nor staff.manage home", async () => {
    mockSettings();
    server.use(me({ ...ownerMe, permissions: ["patients.read"] }));
    renderApp("/settings/permissions");
    await waitFor(() => expect(screen.queryByText(ar["perm.title"])).not.toBeInTheDocument());
  });

  it("gives a manager holding staff.manage the people, and no roles at all", async () => {
    mockSettings();
    server.use(
      me({
        ...ownerMe,
        role: { code: "branch_manager", name_ar: "مدير فرع", name_en: "Branch manager", all_branches: false },
        permissions: ["staff.manage", "schedule.manage", "branches.read"],
      }),
      http.get("/api/v1/staff/role-options/", () =>
        HttpResponse.json([
          { id: 3, code: "doctor", name_ar: "دكتور", name_en: "Doctor", all_branches: false },
          { id: 4, code: "reception", name_ar: "استقبال", name_en: "Reception", all_branches: false },
        ]),
      ),
    );
    renderApp("/settings/permissions");
    // The people are there.
    expect(await screen.findByText("منى عبد الله")).toBeInTheDocument();
    // The roles are not: no roles table, no add-role button, no catalogue request.
    expect(screen.queryByText(ar["perm.add_role"])).not.toBeInTheDocument();
    expect(screen.queryByText(ar["perm.roles"])).not.toBeInTheDocument();
    // And the editor offers no way to change a role or an override.
    const user = userEvent.setup();
    const row = (await screen.findByText("منى عبد الله")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: ar["perm.edit"] }));
    expect(await screen.findByText(ar["perm.role_owner_only"])).toBeInTheDocument();
    // No override picker anywhere in the editor: the catalogue is the owner's.
    expect(screen.queryByLabelText("عرض المرضى")).not.toBeInTheDocument();
    expect(screen.queryByLabelText(ar["perm.role"])).not.toBeInTheDocument();
    expect(screen.getByText(ar["perm.reset_password"])).toBeInTheDocument();
  });

  it("starts the new-person form with no role chosen", async () => {
    mockSettings();
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    await user.click(await screen.findByRole("button", { name: ar["perm.add_staff"] }));
    const select = (await screen.findByLabelText(ar["perm.role"])) as HTMLSelectElement;
    expect(select.value).toBe("0");
    expect(select.options[select.selectedIndex]?.textContent).toBe(ar["perm.pick_role"]);
    // Saving without a choice says so instead of creating an accountant.
    const form = select.closest("form") as HTMLElement;
    await user.click(within(form).getByRole("button", { name: ar["perm.add_staff"] }));
    expect(await screen.findByText(ar["perm.pick_role_error"])).toBeInTheDocument();
  });

  it("opens the owner role read-only, with every permission checked and no save", async () => {
    mockSettings();
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    const ownerRow = (await screen.findByText("مالك", { selector: "b" })).closest(
      "tr",
    ) as HTMLElement;
    await user.click(within(ownerRow).getByRole("button", { name: ar["perm.view"] }));
    const panel = await screen.findByRole("dialog");
    expect(within(panel).getByText(ar["perm.owner_locked_note"])).toBeInTheDocument();
    const boxes = within(panel).getAllByRole("checkbox");
    expect(boxes).toHaveLength(3);
    for (const box of boxes) {
      expect(box).toBeChecked();
      expect(box).toBeDisabled();
    }
    expect(within(panel).queryByRole("button", { name: ar["perm.save"] })).not.toBeInTheDocument();
  });

  it("deletes a custom role after a confirm, and refuses a system role", async () => {
    mockSettings();
    let deleted = false;
    server.use(
      http.delete("/api/v1/roles/9/", () => {
        deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/permissions");
    const receptionRow = (await screen.findByText("استقبال", { selector: "b" })).closest(
      "tr",
    ) as HTMLElement;
    await user.click(within(receptionRow).getByRole("button", { name: ar["perm.edit"] }));
    const systemPanel = await screen.findByRole("dialog");
    expect(within(systemPanel).getByRole("button", { name: ar["perm.delete_role"] })).toBeDisabled();
    expect(within(systemPanel).getByText(ar["perm.delete_system"])).toBeInTheDocument();

    await user.click(within(systemPanel).getByRole("button", { name: ar["perm.close"] }));
    const customRow = (await screen.findByText("منسق معمل", { selector: "b" })).closest(
      "tr",
    ) as HTMLElement;
    await user.click(within(customRow).getByRole("button", { name: ar["perm.edit"] }));
    const panel = await screen.findByRole("dialog");
    await user.click(within(panel).getByRole("button", { name: ar["perm.delete_role"] }));
    await user.click(within(panel).getByRole("button", { name: ar["perm.delete_yes"] }));
    await waitFor(() => expect(deleted).toBe(true));
  });
});
