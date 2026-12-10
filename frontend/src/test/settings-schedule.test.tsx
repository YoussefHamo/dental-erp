import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { describeStaffChange } from "../features/settings/summary";
import type { StaffRow } from "../features/settings/types";
import { renderApp } from "./render";
import { BRANCH, http, HttpResponse, receptionMe, server } from "./server";

const managerMe = {
  ...receptionMe,
  id: 12,
  employee_id: "EMP-2001",
  full_name: "كريم حسن",
  role: { code: "branch_manager", name_ar: "مدير فرع", name_en: "Branch manager", all_branches: false },
  permissions: ["schedule.manage", "appointments.read", "branches.read"],
  branches: [BRANCH(1, "MI", "ميامي")],
};

// Two clinics that share a number, which is why a day is saved by the clinic's id and not by a
// number typed into a box.
const CLINICS = [
  { id: 9, name: "عيادة 1 بيدو", sort_order: 1 },
  { id: 10, name: "عيادة 1 كبار", sort_order: 3 },
];
const COUNTERS = [{ id: 1, name: "كونتر بيدو", sort_order: 0, clinic_ids: [9] }];

const SCHEDULE = {
  branch_id: 1,
  hours: Array.from({ length: 7 }, (_, weekday) => ({
    weekday,
    open_time: "09:00",
    close_time: "23:00",
    is_default: true,
  })),
  clinics_count: 13,
  slot_durations: [15, 30, 45, 60, 90, 120],
  allowed_durations: [15, 30, 45, 60, 90, 120],
  clinics: CLINICS,
  counters: COUNTERS,
};

const DOCTORS = [{ id: 5, employee_id: "EMP-1161", full_name: "د. هدى", days: 6 }];

const WEEK = {
  doctor_id: 5,
  branch_id: 1,
  days: [0, 1, 2, 3, 4, 6].map((weekday) => ({
    weekday,
    start_time: "10:00",
    end_time: "17:00",
    break_start: "13:00",
    break_end: "14:00",
    clinic_number: 1,
    clinic: 9,
    clinic_name: "عيادة 1 بيدو",
  })),
  exceptions: [],
};

const STATUSES = [
  { code: "booked", name_ar: "محجوز", holds_slot: true, releases_slot: false, next: [] },
  { code: "done", name_ar: "تم", holds_slot: false, releases_slot: false, next: [] },
];

function mockSchedule(me: object = managerMe) {
  server.use(
    http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
    http.get("/api/v1/branches/", () =>
      HttpResponse.json({ results: [BRANCH(1, "MI", "ميامي")], next: null }),
    ),
    http.get("/api/v1/settings/branches/1/", () => HttpResponse.json(SCHEDULE)),
    http.get("/api/v1/settings/branches/1/doctors/", () => HttpResponse.json(DOCTORS)),
    http.get("/api/v1/settings/branches/1/doctors/5/", () => HttpResponse.json(WEEK)),
    http.get("/api/v1/statuses/", () => HttpResponse.json(STATUSES)),
  );
}

describe("settings → appointments", () => {
  it("shows the week the branch has now and says it is still the default", async () => {
    mockSchedule();
    renderApp("/settings/appointments");
    expect(await screen.findByRole("heading", { name: ar["sched.title"] })).toBeInTheDocument();
    expect(await screen.findByText(ar["sched.default_note"])).toBeInTheDocument();
    expect(screen.getAllByLabelText(/يفتح/)).toHaveLength(7);
  });

  it("asks in plain words before it saves a changed day", async () => {
    mockSchedule();
    const bodies: unknown[] = [];
    server.use(
      http.put("/api/v1/settings/branches/1/hours/", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json({ ...SCHEDULE, hours: SCHEDULE.hours, });
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/appointments");
    // The list the server accepts: 24-hour values behind 12-hour labels.
    await user.selectOptions(await screen.findByLabelText("الاثنين يفتح"), "10:00");
    await user.click(screen.getByRole("button", { name: ar["sched.save_hours"] }));

    const review = await screen.findByRole("dialog", { name: ar["perm.confirm_title"] });
    expect(within(review).getByText(/مواعيد الاثنين بتتغير من 9:00 AM–11:00 PM إلى 10:00 AM–11:00 PM/)).toBeInTheDocument();
    expect(within(review).queryByText(/hours_order/)).not.toBeInTheDocument();
    expect(bodies).toHaveLength(0);

    await user.click(within(review).getByRole("button", { name: ar["perm.confirm_save"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    const body = bodies[0] as { days: { weekday: number; open_time: string }[] };
    expect(body.days.find((d) => d.weekday === 0)?.open_time).toBe("10:00");
  });

  it("reads every hour as 12-hour text and saves the same 24-hour value as before", async () => {
    mockSchedule();
    const bodies: unknown[] = [];
    server.use(
      http.put("/api/v1/settings/branches/1/hours/", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json({ ...SCHEDULE, hours: SCHEDULE.hours });
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/appointments");
    const open = (await screen.findByLabelText("الاثنين يفتح")) as HTMLSelectElement;
    const labels = Array.from(open.options).map((o) => o.textContent);
    expect(labels).toContain("9:00 AM");
    expect(labels).toContain("12:00 PM");
    expect(labels).toContain("11:00 PM");
    expect(labels).not.toContain("09:00");
    // What the person reads is 12-hour; what is stored is the same "HH:mm" the 24-hour control saved.
    expect(Array.from(open.options).find((o) => o.value === "12:30")?.textContent).toBe("12:30 PM");

    await user.selectOptions(open, "12:30");
    await user.click(screen.getByRole("button", { name: ar["sched.save_hours"] }));
    const review = await screen.findByRole("dialog", { name: ar["perm.confirm_title"] });
    expect(within(review).getByText(/12:30 PM/)).toBeInTheDocument();
    await user.click(within(review).getByRole("button", { name: ar["perm.confirm_save"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    const body = bodies[0] as { days: { weekday: number; open_time: string }[] };
    expect(body.days.find((d) => d.weekday === 0)?.open_time).toBe("12:30");
    // Reopened: the control still shows the saved minute, now as 12-hour text.
    expect((screen.getByLabelText("الاثنين يفتح") as HTMLSelectElement).value).toBe("12:30");
  });

  it("offers the whole day, midnight to 11:45 PM, because the centre sets its own hours", async () => {
    mockSchedule();
    renderApp("/settings/appointments");
    const open = (await screen.findByLabelText("الاثنين يفتح")) as HTMLSelectElement;
    const close = (await screen.findByLabelText("الاثنين يغلق")) as HTMLSelectElement;
    expect(open.options).toHaveLength(96);
    expect(open.options[0]?.textContent).toBe("12:00 AM");
    expect(open.options[open.options.length - 1]?.textContent).toBe("11:45 PM");
    expect(Array.from(open.options).map((o) => o.textContent)).toContain("7:00 AM");
    // 12:00 AM is a closing time too: midnight at the end of that day.
    expect(Array.from(close.options).map((o) => o.textContent)).toContain("12:00 AM");
  });

  it("saves a branch that opens at 7 and closes at midnight, which used to be impossible", async () => {
    mockSchedule();
    const bodies: unknown[] = [];
    server.use(
      http.put("/api/v1/settings/branches/1/hours/", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json({ ...SCHEDULE, hours: SCHEDULE.hours });
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/appointments");
    await user.selectOptions(await screen.findByLabelText("الاثنين يفتح"), "07:00");
    await user.selectOptions(screen.getByLabelText("الاثنين يغلق"), "00:00");
    await user.click(screen.getByRole("button", { name: ar["sched.save_hours"] }));

    const review = await screen.findByRole("dialog", { name: ar["perm.confirm_title"] });
    expect(within(review).getByText(/إلى 7:00 AM–12:00 AM/)).toBeInTheDocument();
    await user.click(within(review).getByRole("button", { name: ar["perm.confirm_save"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    const body = bodies[0] as { days: { weekday: number; open_time: string; close_time: string }[] };
    expect(body.days.find((d) => d.weekday === 0)).toMatchObject({ open_time: "07:00", close_time: "00:00" });
  });

  it("refuses a day that closes before it opens, in words, without sending anything", async () => {
    mockSchedule();
    const bodies: unknown[] = [];
    server.use(
      http.put("/api/v1/settings/branches/1/hours/", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json({ ...SCHEDULE, hours: SCHEDULE.hours });
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/appointments");
    await user.selectOptions(await screen.findByLabelText("الاثنين يفتح"), "18:00");
    await user.selectOptions(screen.getByLabelText("الاثنين يغلق"), "02:00");
    await user.click(screen.getByRole("button", { name: ar["sched.save_hours"] }));
    expect(await screen.findByRole("alert")).toHaveTextContent(ar["sched.err.overnight"]);
    expect(screen.queryByRole("dialog", { name: ar["perm.confirm_title"] })).toBeNull();
    expect(bodies).toHaveLength(0);
  });

  it("keeps the typed week and shows the server's refusal when the save is refused", async () => {
    mockSchedule();
    server.use(
      http.put("/api/v1/settings/branches/1/hours/", () =>
        HttpResponse.json(
          {
            error: {
              code: "doctor_hours_outside_branch",
              message: "د. هدى ساعاتها مش جوه ساعات الفرع يوم الاثنين.",
              field_errors: {},
              trace_id: "t-1",
            },
          },
          { status: 409 },
        ),
      ),
    );
    const user = userEvent.setup();
    renderApp("/settings/appointments");
    await user.selectOptions(await screen.findByLabelText("الاثنين يفتح"), "11:00");
    await user.click(screen.getByRole("button", { name: ar["sched.save_hours"] }));
    await user.click(
      within(await screen.findByRole("dialog", { name: ar["perm.confirm_title"] })).getByRole(
        "button",
        { name: ar["perm.confirm_save"] },
      ),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("د. هدى ساعاتها مش جوه ساعات الفرع");
    expect((screen.getByLabelText("الاثنين يفتح") as HTMLSelectElement).value).toBe("11:00");
  });

  it("shows the eight statuses and offers no way to edit them", async () => {
    mockSchedule();
    renderApp("/settings/appointments");
    expect(await screen.findByText(ar["sched.statuses_hint"])).toBeInTheDocument();
    const statusesCard = (await screen.findByText(ar["sched.statuses"])).closest(".card") as HTMLElement;
    expect(within(statusesCard).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(statusesCard).queryByRole("button")).not.toBeInTheDocument();
  });

  it("picks the doctor's clinic by name and saves the clinic's id, never a number", async () => {
    mockSchedule();
    const bodies: unknown[] = [];
    server.use(
      http.put("/api/v1/settings/branches/1/doctors/5/", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(WEEK);
      }),
    );
    const user = userEvent.setup();
    renderApp("/settings/appointments");
    const monday = (await screen.findByLabelText(`الاثنين ${ar["sched.clinic"]}`)) as HTMLSelectElement;
    // The names the branch gave its clinics, plus "no clinic": a number is not an option.
    expect(Array.from(monday.options).map((o) => o.textContent)).toEqual([
      ar["sched.no_clinic"],
      "عيادة 1 بيدو",
      "عيادة 1 كبار",
    ]);
    expect(monday.value).toBe("9");

    await user.selectOptions(monday, "10");
    await user.click(screen.getByRole("button", { name: ar["sched.save_week"] }));
    const review = await screen.findByRole("dialog", { name: ar["perm.confirm_title"] });
    expect(
      within(review).getByText(/العيادة من عيادة 1 بيدو إلى عيادة 1 كبار/),
    ).toBeInTheDocument();
    await user.click(within(review).getByRole("button", { name: ar["perm.confirm_save"] }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    const body = bodies[0] as { days: Record<string, unknown>[] };
    const day = body.days.find((d) => d.weekday === 0) as Record<string, unknown>;
    expect(day.clinic).toBe(10);
    expect("clinic_number" in day).toBe(false);
  });

  it("sends a reception user home instead of showing the settings", async () => {
    mockSchedule({ ...receptionMe, permissions: ["appointments.read"] });
    renderApp("/settings/appointments");
    await waitFor(() => expect(screen.queryByRole("heading", { name: ar["sched.title"] })).toBeNull());
  });
});

describe("the confirmation reads like a sentence", () => {
  const staff = {
    id: 2,
    employee_id: "EMP-1042",
    full_name: "منى عبد الله",
    role: { id: 4, code: "reception", name_ar: "استقبال", name_en: "Reception" },
    branches: [{ id: 1, code: "MI", name_ar: "ميامي" }],
    overrides: [],
    permissions: [],
    must_change_password: false,
    grade: "",
    grade_name: "",
  } as StaffRow;

  const roles = [
    { id: 4, code: "reception", name_ar: "استقبال", name_en: "Reception", all_branches: false, is_system: true, permissions: [], users_count: 1 },
    { id: 3, code: "doctor", name_ar: "دكتور", name_en: "Doctor", all_branches: false, is_system: true, permissions: [], users_count: 1 },
  ];
  const modules = [
    {
      module_ar: "الفواتير",
      module_en: "Invoices",
      permissions: [{ codename: "payments.take", name_ar: "تحصيل دفعة", name_en: "Take a payment" }],
    },
  ];

  it("names the person's new permission in words, never as a codename", () => {
    const lines = describeStaffChange({
      staff,
      roles,
      branches: [{ id: 1, code: "MI", name_ar: "ميامي" } as never],
      modules,
      roleId: 3,
      branchIds: [1],
      overrides: { "payments.take": "grant" },
      grade: "A",
      grades: [{ code: "A", name_ar: "درجة أولى" }],
    });
    const text = lines.join(" ");
    expect(text).toContain("الدور بيتغير من \"استقبال\" إلى \"دكتور\"");
    expect(text).toContain("يقدر يعمل \"تحصيل دفعة\"");
    expect(text).toContain("درجة أولى");
    expect(text).not.toContain("payments.take");
    expect(text).not.toContain("grant");
  });

  it("says nothing when nothing changed", () => {
    expect(
      describeStaffChange({
        staff,
        roles,
        branches: [{ id: 1, code: "MI", name_ar: "ميامي" } as never],
        modules,
        roleId: 4,
        branchIds: [1],
        overrides: {},
        grade: "",
        grades: [],
      }),
    ).toEqual([]);
  });
});

describe("settings → appointments: one read failing out of several", () => {
  const fail = () =>
    HttpResponse.json(
      { error: { code: "server_error", message: "x", field_errors: {}, trace_id: "t" } },
      { status: 500 },
    );

  it("does not claim there are no doctors when only the doctors read failed", async () => {
    // Hosting failed only this one call, and the page still printed "مفيش دكاترة على الفرع ده." -
    // a claim about a list it had never read. The sweep passes because it fails everything at once;
    // one read failing is the case that happens (Main, 7 Dec).
    mockSchedule();
    server.use(http.get("/api/v1/settings/branches/1/doctors/", fail));
    renderApp("/settings/appointments");
    expect(await screen.findByText(ar["sched.load_error"])).toBeInTheDocument();
    expect(screen.queryByText(ar["sched.no_doctors"])).toBeNull();
    // And the doctor picker does not offer the same sentence as a choice either.
    expect(screen.queryByRole("option", { name: ar["sched.no_doctors"] })).toBeNull();
  });

  it("does not draw an empty week when the doctor's week failed to load", async () => {
    // An empty seven-row grid reads as "this doctor works no days", and the save button would write
    // that grid back over a real week.
    mockSchedule();
    server.use(http.get("/api/v1/settings/branches/1/doctors/5/", fail));
    renderApp("/settings/appointments");
    expect(await screen.findByText(ar["sched.week_load_error"])).toBeInTheDocument();
    // No row of the week grid is drawn: nothing to tick, and nothing to save back.
    expect(screen.queryAllByLabelText(new RegExp(ar["sched.works"]))).toHaveLength(0);
  });
});
