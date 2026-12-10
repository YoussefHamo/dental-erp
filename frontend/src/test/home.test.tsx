import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import type { Me } from "../features/auth/types";
import type { Home, HomeAppointment } from "../features/home/types";
import { BRANCH, http, HttpResponse, managerMe, receptionMe, server } from "./server";
import { renderApp } from "./render";

const appt = (id: number, hour: number, status: HomeAppointment["status"], name: string, doctor = "د. أحمد سمير"): HomeAppointment => ({
  id, start: `2026-12-05T${String(hour).padStart(2, "0")}:15:00+02:00`, end: `2026-12-05T${String(hour).padStart(2, "0")}:45:00+02:00`,
  status, reason: "كشف", patient: { id: 100 + id, full_name: name, file_number: `MI-00010${id}` },
  doctor: { id: 5, full_name: doctor }, branch: { id: 1, code: "MI" },
});

const teamDay: Home = {
  date: "2026-12-05", today: "2026-12-05", view: "team",
  scope: { all_branches: true, branches: [{ id: 1, code: "MI", name_ar: "ميامي" }, { id: 2, code: "SM", name_ar: "سموحة" }] },
  appointments: {
    total: 42, pending: 6, upcoming: 5, overdue: 1,
    by_status: { booked: 4, confirmed: 2, arrived: 1, progress: 1, done: 30, noshow: 1, cancelled: 3, postponed: 0 },
    patients: { seen: 28, new: 5 },
    next: [appt(1, 13, "confirmed", "نورهان سيد"), appt(2, 14, "booked", "محمد فتحي")],
    rows: [],
  },
  money: { collected: "12450.00", cash: "8000.00", refunded: "0.00", outstanding: "3200.00", invoices_issued: 12 },
  approvals_waiting: null,
  branches: [
    { id: 1, code: "MI", name_ar: "ميامي", appointments: 30, collected: "9000.00" },
    { id: 2, code: "SM", name_ar: "سموحة", appointments: 12, collected: "3450.00" },
  ],
};

const doctorMe: Me = {
  ...receptionMe, id: 7, employee_id: "EMP-9002", full_name: "د. أحمد سمير",
  role: { code: "doctor", name_ar: "طبيب", name_en: "Doctor", all_branches: false },
  permissions: ["branches.read", "patients.read", "appointments.read", "appointments.complete"],
};

const doctorDay: Home = {
  date: "2026-12-05", today: "2026-12-05", view: "own",
  scope: { all_branches: false, branches: [{ id: 1, code: "MI", name_ar: "ميامي" }] },
  appointments: {
    total: 3, pending: 2, upcoming: 1, overdue: 1,
    by_status: { booked: 1, confirmed: 1, arrived: 0, progress: 0, done: 1, noshow: 0, cancelled: 0, postponed: 0 },
    patients: { seen: 1, new: 0 },
    next: [appt(2, 14, "confirmed", "محمد فتحي")],
    rows: [appt(1, 9, "done", "سلمى محمود"), appt(2, 14, "confirmed", "محمد فتحي"), appt(3, 15, "booked", "هدى علي")],
  },
  money: null,
  approvals_waiting: null,
  branches: [{ id: 1, code: "MI", name_ar: "ميامي", appointments: 3, collected: null }],
};

const asOwner = () => http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, permissions: ["invoices.read", "appointments.read", "appointments.write"] }));
const asManager = () => http.get("/api/v1/auth/me/", () => HttpResponse.json(managerMe));

describe("the home screen", () => {
  it("lists the reviewer's waiting requests above the day, and draws nothing when there are none", async () => {
    const waiting = {
      count: 2,
      rows: [
        { id: 11, patient_name: "نورهان سيد", company: "شركة النيل", procedure: "علاج عصب", tooth: "16", sent_at: "2026-12-05T09:00:00+02:00" },
        { id: 12, patient_name: "هدى علي", company: "شركة النيل", procedure: "تركيبات زيركون", tooth: "26", sent_at: null },
      ],
    };
    server.use(asOwner(), http.get("/api/v1/home/", () => HttpResponse.json({ ...teamDay, approvals_waiting: waiting })));
    renderApp("/");
    const block = await screen.findByTestId("home-approvals");
    expect(block).toHaveTextContent("نورهان سيد");
    expect(block).toHaveTextContent("هدى علي");
    expect(screen.getByRole("link", { name: ar["home.approvals.open"] })).toHaveAttribute("href", "/approvals");
  });

  it("draws no approvals block when the count is zero", async () => {
    server.use(asOwner(), http.get("/api/v1/home/", () => HttpResponse.json({ ...teamDay, approvals_waiting: { count: 0, rows: [] } })));
    renderApp("/");
    await screen.findByText("42");
    expect(screen.queryByTestId("home-approvals")).toBeNull();
  });

  it("shows the day's numbers, the branches and the next visits", async () => {
    server.use(asOwner(), http.get("/api/v1/home/", () => HttpResponse.json(teamDay)));
    renderApp("/");

    expect(await screen.findByText("42")).toBeInTheDocument();
    expect(screen.getByText("12,450.00")).toBeInTheDocument();
    expect(screen.getByText("3,200.00")).toBeInTheDocument();
    expect(screen.getByText("28")).toBeInTheDocument();
    expect(screen.getByText("12 فاتورة")).toBeInTheDocument();
    expect(screen.getByText(ar["home.scope.all"])).toBeInTheDocument();
    // Times are the app's one 12-hour clock, on the Cairo wall clock.
    expect(screen.getAllByText("1:15 PM").length).toBeGreaterThan(0);
    // Per branch, the day's appointments and what each branch collected.
    expect(screen.getByText("سموحة")).toBeInTheDocument();
    expect(screen.getByText("9,000.00")).toBeInTheDocument();
    expect(screen.getByText("3,450.00")).toBeInTheDocument();
    // Every status has a chip, including the ones with nothing in them.
    expect(screen.getByText(ar["status.postponed"])).toBeInTheDocument();
    expect(screen.queryByText(ar["home.none_next"])).not.toBeInTheDocument();
  });

  it("draws a doctor's own day and no money at all", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(doctorMe)),
      http.get("/api/v1/home/", () => HttpResponse.json(doctorDay)),
    );
    renderApp("/");

    expect(await screen.findByText(ar["home.next_patient"])).toBeInTheDocument();
    expect(screen.getAllByText("محمد فتحي").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2:15 PM").length).toBeGreaterThan(0);
    expect(screen.getByText(ar["home.doctor.list"])).toBeInTheDocument();
    // The scope line says whose branches it is listing: a bare pair of names reads as a filter.
    expect(screen.getAllByText(`${ar["shell.branch_label"]} ميامي`).length).toBeGreaterThan(0);
    // فاضل counts only what is still ahead; the visit whose hour has passed is متأخر, in the card
    // and on its own row.
    // One متأخر on the card and one on the row whose hour has passed.
    expect(screen.getAllByText(ar["booking.late"]).length).toBeGreaterThan(1);
    expect(screen.getByText("سلمى محمود")).toBeInTheDocument();
    // No money card, no branch comparison, no outstanding figure.
    expect(screen.queryByText(ar["home.kpi.collected"])).not.toBeInTheDocument();
    expect(screen.queryByText(ar["home.kpi.outstanding"])).not.toBeInTheDocument();
    expect(screen.queryByText(ar["home.col.branch"])).not.toBeInTheDocument();
  });

  it("asks for the branch the shell shows, and redraws when the branch changes", async () => {
    window.sessionStorage.clear();
    const asked: (string | null)[] = [];
    const day = (total: number): Home => ({
      ...teamDay,
      appointments: { ...teamDay.appointments!, total, pending: 0, upcoming: 0, overdue: 0, next: [], by_status: { ...teamDay.appointments!.by_status, done: total, booked: 0, confirmed: 0, arrived: 0, progress: 0, noshow: 0, cancelled: 0 } },
      money: { ...teamDay.money!, collected: total === 0 ? "0.00" : "777.00" },
    });
    server.use(
      asManager(),
      http.get("/api/v1/home/", ({ request }) => {
        const b = new URL(request.url).searchParams.get("branch");
        asked.push(b);
        return HttpResponse.json(b === "3" ? day(0) : day(37));
      }),
    );
    renderApp("/");
    await screen.findAllByText("777.00", { exact: false });
    expect(asked[0]).toBe("2");
    await userEvent.click(screen.getByRole("button", { name: ar["shell.branch_switch"] }));
    await userEvent.click(await screen.findByRole("option", { name: /نادي سموحة/ }));
    await waitFor(() => expect(asked).toContain("3"));
    await waitFor(() => expect(screen.queryAllByText("777.00", { exact: false })).toHaveLength(0));
  });

  describe("the all-branches view", () => {
    const ownerMe = (): Me => ({
      ...managerMe, id: 3, employee_id: "EMP-9001", full_name: "يوسف محمد",
      role: { code: "owner", name_ar: "مالك", name_en: "Owner", all_branches: true },
      permissions: ["invoices.read", "appointments.read", "appointments.write", "branches.read"],
      branches: [BRANCH(2, "SM", "سموحة"), BRANCH(3, "NS", "نادي سموحة")],
    });
    const serve = (me: Me, asked: (string | null)[]) =>
      server.use(
        http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
        http.get("/api/v1/home/", ({ request }) => {
          const b = new URL(request.url).searchParams.get("branch");
          asked.push(b);
          const all = b === null;
          return HttpResponse.json({
            ...teamDay,
            scope: all && me.role.all_branches ? teamDay.scope : { all_branches: false, branches: all ? me.branches.map((x) => ({ id: x.id, code: x.code, name_ar: x.name_ar })) : [{ id: Number(b), code: "X", name_ar: b === "3" ? "نادي سموحة" : "سموحة" }] },
            appointments: { ...teamDay.appointments!, total: all ? 90 : 11 },
          });
        }),
      );

    it("is offered to the owner and the manager, and says كل الفروع only over the centre's figures", async () => {
      window.sessionStorage.clear();
      const asked: (string | null)[] = [];
      serve(ownerMe(), asked);
      renderApp("/");
      await screen.findByText("11");
      expect(asked.at(-1)).toBe("2");
      expect(screen.queryByText(ar["home.scope.all"], { selector: ".page-head__sub" })).toBeNull();
      await userEvent.click(screen.getByRole("button", { name: ar["home.scope.all"] }));
      await screen.findByText("90");
      expect(asked.at(-1)).toBeNull();
      expect(screen.getByText(ar["home.scope.all"], { selector: ".page-head__sub" })).toBeInTheDocument();
      // A branch picked in the top bar takes the screen back to that branch.
      await userEvent.click(screen.getByRole("button", { name: ar["shell.branch_switch"] }));
      await userEvent.click(await screen.findByRole("option", { name: /نادي سموحة/ }));
      await screen.findByText("11");
      expect(asked.at(-1)).toBe("3");
      expect(screen.queryByText(ar["home.scope.all"], { selector: ".page-head__sub" })).toBeNull();
    });

    it("gives the manager their own branches, named as theirs", async () => {
      window.sessionStorage.clear();
      const asked: (string | null)[] = [];
      serve(managerMe, asked);
      renderApp("/");
      await screen.findByText("11");
      await userEvent.click(screen.getByRole("button", { name: ar["home.scope.mine"] }));
      await screen.findByText("90");
      expect(screen.getByText(`${ar["home.scope.mine"]}: سموحة · نادي سموحة`, { selector: ".page-head__sub" })).toBeInTheDocument();
    });

    it("is not drawn at all for a one-branch account", async () => {
      window.sessionStorage.clear();
      const asked: (string | null)[] = [];
      serve(receptionMe, asked);
      renderApp("/");
      await waitFor(() => expect(asked.length).toBeGreaterThan(0));
      await screen.findByText("11");
      expect(screen.queryByRole("group", { name: ar["home.scope.control"] })).toBeNull();
    });
  });

  it("asks for the day the arrows move to", async () => {
    const asked: string[] = [];
    server.use(
      asManager(),
      http.get("/api/v1/home/", ({ request }) => {
        asked.push(new URL(request.url).searchParams.get("date") ?? "");
        return HttpResponse.json(teamDay);
      }),
    );
    renderApp("/");
    await screen.findByText("42");
    await userEvent.click(screen.getByRole("button", { name: ar["booking.prev_day"] }));
    await waitFor(() => expect(asked).toHaveLength(2));
    const [first, second] = asked;
    expect(second! < first!).toBe(true);
  });

  it("lands on a real screen for a role with no operational numbers", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () =>
        HttpResponse.json({
          ...receptionMe,
          role: { code: "warehouse", name_ar: "مخزن", name_en: "Warehouse", all_branches: false },
          permissions: ["branches.read"],
        }),
      ),
      http.get("/api/v1/home/", () =>
        HttpResponse.json({
          ...teamDay, view: "basic", appointments: null, money: null,
          branches: [{ id: 1, code: "MI", name_ar: "ميامي", appointments: 0, collected: null }],
        }),
      ),
    );
    renderApp("/");

    expect(await screen.findByText(ar["home.basic"])).toBeInTheDocument();
    expect(screen.getByText("ميامي")).toBeInTheDocument();
    // The old empty-state line is gone from every screen.
    expect(screen.queryByText("لا توجد شاشات تشغيلية في هذه المرحلة.")).not.toBeInTheDocument();
  });

  it("says a refusal is a permission, not a failure, and offers no retry", async () => {
    server.use(
      asOwner(),
      http.get("/api/v1/home/", () =>
        HttpResponse.json(
          { error: { code: "permission_denied", message: "Not allowed.", field_errors: {}, trace_id: "t" } },
          { status: 403 },
        ),
      ),
    );
    renderApp("/");
    expect(await screen.findByText(ar["common.forbidden"])).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: ar["common.retry"] })).toBeNull();
    expect(screen.queryByText(ar["home.load_error"])).toBeNull();
  });

  it("says so when the day could not be read, and offers a retry", async () => {
    server.use(
      asOwner(),
      http.get("/api/v1/home/", () => HttpResponse.json({ error: { code: "boom", message: "x", field_errors: {}, trace_id: "t" } }, { status: 500 })),
    );
    renderApp("/");
    expect(await screen.findByText(ar["home.load_error"])).toBeInTheDocument();
    expect(screen.getByRole("button", { name: ar["common.retry"] })).toBeInTheDocument();
  });
});

describe("the new-patients figure", () => {
  // The figure is the day's, and the day is the branch's: a home request without a branch answers
  // for the centre, so a branch screen showing it would report other branches' new patients under
  // this branch's name (reviewer, 6 Dec - correct today, and nothing guarded it).
  const twoBranches = {
    ...receptionMe,
    branches: [BRANCH(1, "MI", "ميامي"), BRANCH(2, "SM", "سموحة")],
    default_branch_id: 2,
  };

  it("is the branch's, and the request names that branch", async () => {
    const asked: string[] = [];
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(twoBranches)),
      http.get("/api/v1/home/", ({ request }) => {
        asked.push(new URL(request.url).search);
        return HttpResponse.json({
          ...teamDay,
          scope: { all_branches: false, branches: [BRANCH(2, "SM", "سموحة")] },
          appointments: { ...teamDay.appointments, patients: { seen: 9, new: 2 } },
          branches: [],
        });
      }),
    );
    window.sessionStorage.setItem("dental.branch", "2");
    renderApp("/");
    expect(await screen.findByText("+2")).toBeInTheDocument();
    expect(screen.getByText(ar["home.kpi.new"])).toBeInTheDocument();
    expect(asked[0]).toContain("branch=2");
    window.sessionStorage.removeItem("dental.branch");
  });

  it("still answers when the account has no branch to name", async () => {
    const asked: string[] = [];
    server.use(
      http.get("/api/v1/auth/me/", () =>
        HttpResponse.json({ ...receptionMe, branches: [], default_branch_id: null }),
      ),
      http.get("/api/v1/home/", ({ request }) => {
        asked.push(new URL(request.url).search);
        return HttpResponse.json(teamDay);
      }),
    );
    window.sessionStorage.removeItem("dental.branch");
    renderApp("/");
    expect(await screen.findByText("+5")).toBeInTheDocument();
    expect(asked[0]).not.toContain("branch=");
  });
});

describe("the home screen's own helpers", () => {
  it("names a branch that has no branch list", async () => {
    // A single-branch account: the head still says which branch, and there is no comparison table.
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, branches: [BRANCH(1, "MI", "ميامي")], permissions: ["invoices.read", "appointments.read"] })),
      http.get("/api/v1/home/", () => HttpResponse.json({ ...teamDay, scope: { all_branches: false, branches: [{ id: 1, code: "MI", name_ar: "ميامي" }] }, branches: [teamDay.branches[0]!] })),
    );
    renderApp("/");
    expect(await screen.findByText("ميامي")).toBeInTheDocument();
    expect(screen.queryByText(ar["home.col.branch"])).not.toBeInTheDocument();
  });
});
