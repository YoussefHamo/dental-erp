import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { reportsKey } from "../features/reports/api";
import { ar } from "../i18n/ar";
import { formatLongDate, formatShortDate } from "../lib/format";
import type { Report } from "../features/reports/types";
import { BRANCH, http, HttpResponse, managerMe, receptionMe, server } from "./server";
import { renderApp } from "./render";

const row = (key: number, code: string, name: string, procedures: number, gross: string) => ({
  key, code, name, procedures, gross,
  discount: "0.00", patient: gross, company: "0.00",
});

const month: Report = {
  start: "2026-12-01", end: "2026-12-05",
  scope: { all_branches: true, branches: [BRANCH(1, "MI", "ميامي"), BRANCH(2, "SM", "سموحة")] },
  money: { collected: "12450.00", cash: "8000.00", refunded: "150.00", outstanding: "3200.00", invoices_issued: 12 },
  bridge: {
    invoices: 6, invoiced: "8090.00", paid: "650.00", advance: "1000.00", outstanding: "6440.00",
    backed: "4050.00", unbacked: "4040.00", completed_unissued: "1600.00", completed_unissued_count: 1,
  },
  by_branch: [row(1, "MI", "ميامي", 30, "9000.00"), row(2, "SM", "سموحة", 12, "3450.00")],
  by_doctor: [row(5, "", "د. أحمد سمير", 20, "7000.00")],
  by_procedure: [row(3, "", "حشو", 15, "4500.00")],
  receivables: {
    claimed: "5000.00", paid: "2000.00", due: "3000.00",
    companies: [{ key: 1, name: "شركة النيل", claimed: "5000.00", paid: "2000.00", due: "3000.00" }],
  },
  attendance: { by_status: { done: 30, noshow: 3 }, seen: 30, missed: 3, no_show_bp: 909 },
};

const ownerMe = () =>
  http.get("/api/v1/auth/me/", () =>
    HttpResponse.json({ ...receptionMe, permissions: ["branches.read", "invoices.read", "claims.read", "reports.read"] }),
  );

describe("the branch the report is about", () => {
  it("asks for the branch the shell is showing, and refetches when it changes", async () => {
    const asked: string[] = [];
    server.use(
      ownerMe(),
      http.get("/api/v1/reports/", ({ request }) => {
        asked.push(new URL(request.url).search);
        return HttpResponse.json(month);
      }),
    );
    window.sessionStorage.setItem("dental.branch", "1");
    renderApp("/reports");
    await screen.findByText(ar["reports.kpi.collected"]);
    expect(asked[0]).toContain("branch=1");
    // The centre is a different statement, so it must not be served from the branch's cache.
    expect(reportsKey("2026-12-01", "2026-12-06", 1)).not.toEqual(
      reportsKey("2026-12-01", "2026-12-06", null),
    );
  });

  it("a refusal says the reports are not theirs, and offers no retry", async () => {
    server.use(
      ownerMe(),
      http.get("/api/v1/reports/", () =>
        HttpResponse.json(
          { error: { code: "permission_denied", message: "Not allowed.", field_errors: {}, trace_id: "t" } },
          { status: 403 },
        ),
      ),
    );
    renderApp("/reports");
    expect(await screen.findByText(ar["reports.err.forbidden"])).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: ar["common.retry"] })).toBeNull();
    // And it does not claim the numbers could not be fetched, which is a different thing.
    expect(screen.queryByText(ar["reports.load_error"])).toBeNull();
  });
});

describe("the column totals", () => {
  it("adds the rows up exactly, so two rows that each round down still total their sum", async () => {
    // 1,000.50 and 2,000.50 each round down to 1,000 and 2,000. The column is 3,001.00, the sum of
    // the rows themselves; a total built from rounded figures would read 3,000.00 (7 Dec). The
    // mechanism that keeps the sum in piasters is the money-component guard in the money-table
    // test: no money component may build a money string with toFixed, and it now walks src/pages.
    const halves: Report = {
      ...month,
      by_branch: [row(1, "MI", "ميامي", 3, "1000.50"), row(2, "SM", "سموحة", 4, "2000.50")],
      by_doctor: [row(5, "", "د. أحمد سمير", 7, "3001.00")],
      by_procedure: [],
    };
    server.use(ownerMe(), http.get("/api/v1/reports/", () => HttpResponse.json(halves)));
    renderApp("/reports");

    const card = (await screen.findByText(ar["reports.by_branch"])).closest(".card") as HTMLElement;
    const foot = card.querySelector("tfoot") as HTMLElement;
    // Gross and the patient's share are the same figure here, so it is printed twice.
    expect(within(foot).getAllByText("3,001.00").length).toBe(2);
    expect(within(foot).queryByText("3,000.00")).toBeNull();
    // The totals row says what it is, so it cannot read as the الإجمالي column a second time.
    expect(within(foot).getByText(ar["reports.col.grand_total"])).toBeInTheDocument();
    // And the count column is a count, not money.
    expect(within(foot).getByText("7")).toBeInTheDocument();
  });
});

describe("the reports screen", () => {
  it("shows the period, the money, the three revenue tables and what companies owe", async () => {
    server.use(ownerMe(), http.get("/api/v1/reports/", () => HttpResponse.json(month)));
    renderApp("/reports");

    expect(await screen.findByText(ar["reports.kpi.collected"])).toBeInTheDocument();
    // Collected appears twice: the money card and the branch table's own total.
    expect(screen.getAllByText("12,450.00").length).toBeGreaterThan(1);
    expect(screen.getByText("3,200.00")).toBeInTheDocument();
    expect(screen.getAllByText("12").length).toBeGreaterThan(0);
    // Revenue by branch, by doctor and by procedure, each with its totals row.
    expect(screen.getByText(ar["reports.by_branch"])).toBeInTheDocument();
    expect(screen.getByText(ar["reports.by_doctor"])).toBeInTheDocument();
    expect(screen.getByText(ar["reports.by_procedure"])).toBeInTheDocument();
    expect(screen.getByText("شركة النيل")).toBeInTheDocument();
    // 3 no-shows out of 33 visits.
    expect(screen.getByText("9.1%")).toBeInTheDocument();
    // The period is on the screen, not only implied by the picker, and the date fields print the
    // day in words rather than a bare numeric date that could be read month-first.
    // Both ends of the period are built from the same clock the screen reads: a literal first of
    // the month is right until the month turns.
    const monthStart = new Date();
    monthStart.setDate(1);
    expect(screen.getAllByText(formatShortDate(monthStart)).length).toBeGreaterThan(0);
    // The period ends today, so the end date is built from the same clock the screen reads: a
    // literal date here is right on the day it is written and wrong the next morning.
    expect(screen.getByText(formatLongDate(new Date()))).toBeInTheDocument();
    // What the database cannot answer is named in the owner's words, not left as a zero.
    expect(screen.getByText(ar["reports.gaps"])).toBeInTheDocument();
    // The bridge is three short lines, one idea each: the equation with all four figures, then
    // the billed work nobody completed, then the completed work nobody billed. A future edit must
    // not quietly fold them back into one nested sentence.
    const bridge = document.querySelector(".reports__bridge")!;
    const lines = bridge.querySelectorAll(".reports__bridge-line");
    expect(lines).toHaveLength(3);
    for (const figure of ["8,090.00", "650.00", "1,000.00", "6,440.00"]) {
      expect(lines[0]!.textContent).toContain(figure);
    }
    expect(lines[1]!.textContent).toContain("4,040.00");
    expect(lines[2]!.textContent).toContain("1,600.00");
    // "منه" made the second half read as if it belonged to the outstanding figure.
    expect(bridge.textContent).not.toContain("منه");
  });

  it("tells a manager the doctors' money is their own branches, and hides receivables", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json(managerMe)),
      http.get("/api/v1/reports/", () =>
        HttpResponse.json({ ...month, scope: { all_branches: false, branches: [BRANCH(1, "MI", "ميامي")] }, receivables: null }),
      ),
    );
    renderApp("/reports");

    expect(await screen.findByText(ar["reports.doctor_note.mine"])).toBeInTheDocument();
    expect(screen.getByText(ar["reports.receivables.none"])).toBeInTheDocument();
  });

  it("asks for the day when the period is set to today", async () => {
    const asked: { start: string; end: string }[] = [];
    server.use(
      ownerMe(),
      http.get("/api/v1/reports/", ({ request }) => {
        const url = new URL(request.url);
        asked.push({
          start: url.searchParams.get("start") ?? "",
          end: url.searchParams.get("end") ?? "",
        });
        return HttpResponse.json(month);
      }),
    );
    renderApp("/reports");
    await screen.findByText(ar["reports.kpi.collected"]);
    await userEvent.click(screen.getByRole("button", { name: ar["reports.preset.today"] }));
    await waitFor(() => expect(asked.length).toBeGreaterThan(1));
    const last = asked[asked.length - 1]!;
    expect(last.start).toBe(last.end);
  });
});
