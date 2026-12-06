import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

import type { Me } from "../features/auth/types";

export const BRANCH = (id: number, code: string, name_ar: string) => ({
  id, code, name_ar, name_en: code, address: "", phone: "", is_active: true,
});

export const receptionMe: Me = {
  id: 1, employee_id: "EMP-1042", full_name: "منى عبد الله", email: "",
  role: { code: "reception", name_ar: "استقبال", name_en: "Reception", all_branches: false },
  permissions: [],
  money_own_shift: false,
  branches: [BRANCH(1, "MI", "ميامي")],
};

export const managerMe: Me = {
  ...receptionMe, id: 2, employee_id: "EMP-2001", full_name: "كريم حسن",
  role: { code: "branch_manager", name_ar: "مدير فرع", name_en: "Branch manager", all_branches: false },
  branches: [BRANCH(2, "SM", "سموحة"), BRANCH(3, "NS", "نادي سموحة")],
};

export const authError = (code: string, status: number, field_errors = {}) =>
  HttpResponse.json({ error: { code, message: "x", field_errors, trace_id: "tr-123" } }, { status });

export const server = setupServer(
  http.get("/api/v1/auth/csrf/", () => HttpResponse.json({ detail: "ok" })),
  http.get("/api/v1/billing/grades/", () => HttpResponse.json([])),
  // The patient money tab asks for these two whatever else it shows; empty by default.
  http.get("/api/v1/patients/:id/billable/", () => HttpResponse.json([])),
  http.get("/api/v1/advances/", () => HttpResponse.json([])),
  // The chart's procedures table asks for the patient's approvals; empty by default.
  http.get("/api/v1/approvals/", () => HttpResponse.json([])),
  // The reviewer's screen also lists claims sent to a company; empty by default.
  http.get("/api/v1/claims/", () => HttpResponse.json([])),
  // The rail badge asks for the undo queue on every signed-in screen; empty by default.
  http.get("/api/v1/chart/undo-requests/", () => HttpResponse.json({ results: [] })),
  // The bell in the rail asks for the caller's notices on every signed-in screen.
  http.get("/api/v1/notifications/", () => HttpResponse.json({ unread: 0, results: [] })),
  // The shift screen and the invoice list's counter switcher ask for the branch's drawers.
  http.get("/api/v1/counters/", () => HttpResponse.json([])),
  // Every open screen asks the branch whether anything moved; by default nothing has.
  http.get("/api/v1/live/", () =>
    HttpResponse.json({ now: "", branch: 1, appointments: null, chart: null, notifications: null }),
  ),
  // The reports screen: an empty current month by default, so a test that lands there never hangs.
  http.get("/api/v1/reports/", () =>
    HttpResponse.json({
      start: "2026-12-01", end: "2026-12-05",
      scope: { all_branches: false, branches: [BRANCH(1, "MI", "ميامي")] },
      money: { collected: "0.00", cash: "0.00", refunded: "0.00", outstanding: "0.00", invoices_issued: 0 },
      by_branch: [], by_doctor: [], by_procedure: [],
      receivables: null,
      attendance: { by_status: {}, seen: 0, missed: 0, no_show_bp: null },
    })),
  // The home screen loads on "/" and on the way in from login; a quiet day by default.
  http.get("/api/v1/home/", () =>
    HttpResponse.json({
      date: "2026-12-05", today: "2026-12-05", view: "basic",
      scope: { all_branches: false, branches: [BRANCH(1, "MI", "ميامي")] },
      appointments: null, money: null,
      branches: [{ id: 1, code: "MI", name_ar: "ميامي", appointments: 0, collected: null }],
    })),
);
export { http, HttpResponse };
