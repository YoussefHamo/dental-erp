import { waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { routes } from "../App";
import type { MessageKey } from "../i18n";
import { ar } from "../i18n/ar";
import { BRANCH, HttpResponse, authError, http, server } from "./server";
import { renderApp } from "./render";

/** Every screen, with every read failing: none of them may say there is nothing there.
 *
 *  The per-screen tests say why one screen fails. This says that no screen can quietly stop
 *  failing - including a screen nobody has written yet, because the list of routes comes from the
 *  router rather than from a list someone maintains (Main, 6 Dec).
 */

// Every permission, so no screen sends the sweep somewhere else: a route that redirects away is a
// route the sweep never tested.
const PERMS = [
  "appointments.complete", "appointments.read", "appointments.write", "approvals.decide",
  "approvals.read", "approvals.request", "branches.manage", "branches.read", "chart.read",
  "chart.undo_request", "chart.write", "claims.manage", "claims.read", "companies.manage",
  "companies.prices.manage", "companies.read", "crm.callcentre", "crm.complaint_manage",
  "crm.moderation", "invoices.discount", "invoices.read", "invoices.void", "invoices.write",
  "national_id", "patients.medical", "patients.read", "patients.write", "payments.refund_approve",
  "payments.refund_execute", "payments.refund_request", "payments.take", "plans.accept",
  "plans.read", "plans.write", "pricing.manage", "pricing.read", "roles.manage",
  "schedule.manage", "shifts.review", "staff.manage",
];

const me = {
  id: 1, employee_id: "EMP-9001", full_name: "يوسف محمد", email: "",
  role: { code: "owner", name_ar: "مالك", name_en: "Owner", all_branches: true },
  permissions: PERMS, money_own_shift: false, branches: [BRANCH(1, "MI", "ميامي")],
};

/** The routes the router actually serves, with a placeholder id where one is needed. */
const paths: string[] = [];
const walk = (list: typeof routes, prefix = "") => {
  for (const route of list) {
    const here = route.path ? `${prefix}/${route.path}`.replace(/\/+/g, "/") : prefix;
    if (route.path && !route.children) paths.push(here.replace(/:\w+/g, "1"));
    if (route.children) walk(route.children, here);
  }
};
walk(routes);

/** Screens that read nothing, so a failed read cannot leave them claiming to be empty. */
const NO_LOAD = new Set(["/login", "/password", "/patients/new"]);

/** What a screen may never say while it does not know: one line per empty state, listed by key.
 *
 *  This used to be every key with "empty" in its name, which is not the same thing: none_pending,
 *  no_doctors, none_next, no_times, none_today and common.none are empty states too, and /shift/review
 *  and /settings/appointments both said their line with every read failed while this net passed them
 *  (Main, 6 Dec). Adding an empty state is one line here.
 *
 *  Left out on purpose: keys that are a cell's placeholder rather than a claim about a list
 *  (bill.no_number, sched.no_break, perm.no_grade, shift.no_counter, pt.chart.plan_none), error
 *  messages, and common.none, whose "لا يوجد" is a word a table puts in one cell and not a screen
 *  saying the list is empty. */
const EMPTY_KEYS: MessageKey[] = [
  // the day, the branch, the waiting list
  "home.none_next", "home.doctor.none", "branch.none", "waitlist.empty",
  // booking
  "booking.no_times", "booking.no_doctors", "booking.none_today", "booking.patient_none", "booking.no_actions",
  // patients
  "patients.empty_list", "patients.empty_search", "patients.xray.empty", "patients.rx.empty",
  "patients.consent.empty", "patients.audit.empty", "patients.medical.empty", "patients.medical.no_allergies",
  "patients.payer.no_companies", "pt.appts.empty", "pt.money.empty", "pt.money.billable_empty",
  "pt.money.deposit_empty", "pt.plan.empty", "pt.chart.entries_empty",
  // money
  "bill.empty", "bill.empty_needs_counter", "refund.empty", "claims.empty", "approvals.empty",
  "co.empty", "co.prices_empty", "pr.empty", "undos.empty",
  // the desk and the review screens
  "shift.none", "shift.review.none_pending", "shift.review.empty",
  "crm.empty", "crm.complaints_empty", "crm.report.no_contacts", "notifications.empty", "notifications.none_unread",
  // reports, staff, settings
  "reports.empty", "reports.receivables.empty", "reports.receivables.none", "reports.attendance.none",
  "perm.empty_roles", "perm.empty_staff", "br.empty",
  "sched.no_doctors", "sched.no_clinics_yet", "sched.counters_none",
];
const EMPTY_WORDS = EMPTY_KEYS.map((key) => ar[key]);

/** The innermost <main>: the screen itself, with the shell's <main> outside it. */
const pageRegion = (): HTMLElement | null => {
  const mains = document.querySelectorAll<HTMLElement>("main");
  return mains[mains.length - 1] ?? null;
};

const shellOk = () =>
  server.use(
    // The shell has to keep working or the page never mounts: these come first because msw checks
    // the handlers in the order they were added.
    http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
    http.get("/api/v1/auth/csrf/", () => HttpResponse.json({ detail: "ok" })),
    http.get("/api/v1/branches/", () => HttpResponse.json([BRANCH(1, "MI", "ميامي")])),
    http.get("/api/v1/counters/", () => HttpResponse.json([])),
    // Everything else a screen reads, failing.
    http.get(/\/api\/v1\/.*/, () => authError("server_error", 500)),
  );

describe("every screen with every read failing", () => {
  for (const path of paths) {
    const skip = NO_LOAD.has(path);
    it.skipIf(skip)(`${path} says it could not load, and never that there is nothing`, async () => {
      shellOk();
      renderApp(path);
      // The page's own region, not the shell around it: an alert in the rail says nothing about
      // whether this screen knows why it is empty. The shell wraps the page in its own <main>, so
      // the page is the innermost one - the old querySelector("main") took the shell's.
      await waitFor(() => {
        const page = pageRegion();
        expect(page).not.toBeNull();
        expect(page?.querySelector('[role="alert"]')).not.toBeNull();
      }, { timeout: 5000 });
      const text = pageRegion()?.textContent ?? "";
      for (const words of EMPTY_WORDS) {
        expect(text, `${path} says "${words}" while it does not know`).not.toContain(words);
      }
    });
  }
});
