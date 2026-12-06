import { waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { routes } from "../App";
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

/** What a screen may never say while it does not know. Taken from the catalogue, not typed out, so
 *  a new empty state is covered the day its words are added. */
const EMPTY_WORDS = Object.entries(ar)
  .filter(([key]) => key.includes("empty"))
  .filter(([key]) => !key.startsWith("patients.audit.empty_value") && !key.includes(".err."))
  .map(([, words]) => words);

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
      // whether this screen knows why it is empty.
      await waitFor(() => {
        const main = document.querySelector("main");
        expect(main).not.toBeNull();
        expect(main?.querySelector('[role="alert"]')).not.toBeNull();
      }, { timeout: 5000 });
      const text = document.querySelector("main")?.textContent ?? "";
      for (const words of EMPTY_WORDS) {
        expect(text).not.toContain(words);
      }
    });
  }
});
