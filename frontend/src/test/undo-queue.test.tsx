import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { http, HttpResponse, managerMe, server } from "./server";
import { renderApp } from "./render";

const manager = {
  ...managerMe,
  permissions: ["chart.read", "chart.undo_request", "chart.undo_approve", "branches.read"],
};

const row = (id: number, canDecide: boolean, requestedBy = { id: 9, name: "د. أحمد سالم" }) => ({
  id,
  entry: id * 10,
  status: "requested",
  reason: id === 1 ? "السن الغلط" : "المريضة قالت ما اتعملش",
  requested_by: requestedBy,
  requested_at: "2026-12-05T09:00:00+02:00",
  decided_by: null,
  decided_at: null,
  decision_note: "",
  direct: false,
  applied_at: null,
  patient: 5,
  patient_name: "نورهان سيد عبد الحميد",
  branch: 2,
  branch_name: "سموحة",
  tooth: "16",
  procedure: "كمبوزيت كلاس 1",
  can_decide: canDecide,
  waiting_on: canDecide ? null : { id: 12, name: "د. سلمى فتحي" },
});

const signedIn = http.get("/api/v1/auth/me/", () => HttpResponse.json(manager));

beforeEach(() => {
  server.use(signedIn);
});

test("the queue shows what the manager can answer and what he cannot", async () => {
  server.use(
    http.get("/api/v1/chart/undo-requests/", () =>
      HttpResponse.json({ results: [row(1, true), row(2, false)] }),
    ),
  );
  renderApp("/undos");
  const rows = await screen.findAllByText("كمبوزيت كلاس 1", { exact: false });
  expect(rows).toHaveLength(2);
  // The patient names the card; the branch shows because this manager sees more than one.
  expect(screen.getAllByText("نورهان سيد عبد الحميد")).toHaveLength(2);
  expect(screen.getAllByText("سموحة").length).toBeGreaterThan(0);
  const first = rows[0]!.closest(".undos__row") as HTMLElement;
  const second = rows[1]!.closest(".undos__row") as HTMLElement;
  expect(within(first).getByText("السن الغلط", { exact: false })).toBeInTheDocument();
  expect(within(first).getByRole("button", { name: "اعتماد" })).toBeInTheDocument();
  expect(within(first).getByRole("button", { name: "رفض" })).toBeInTheDocument();
  expect(within(second).queryByRole("button", { name: "اعتماد" })).not.toBeInTheDocument();
  // The card names who the request waits on, not just that it is not this manager.
  expect(within(second).getByText("لست المخوّل بالرد على هذا الطلب", { exact: false })).toBeInTheDocument();
  expect(within(second).getByText("د. سلمى فتحي", { exact: false })).toBeInTheDocument();
  // The rail badge counts only what this caller can answer.
  expect(await screen.findByLabelText("طلبات تراجع بانتظار ردك")).toHaveTextContent("1");
});

test("approving sends the decision and a refuse needs its note", async () => {
  let decided: unknown = null;
  server.use(
    http.get("/api/v1/chart/undo-requests/", () => HttpResponse.json({ results: [row(1, true)] })),
    http.post("/api/v1/chart/undo-requests/1/decide/", async ({ request }) => {
      decided = await request.json();
      return HttpResponse.json({ ...row(1, true), status: "approved" });
    }),
  );
  renderApp("/undos");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "اعتماد" }));
  await waitFor(() => expect(decided).toEqual({ decision: "approve" }));
  // Refuse without a note stays on the screen with the reason error.
  await user.click(await screen.findByRole("button", { name: "رفض" }));
  await user.click(screen.getByRole("button", { name: "تأكيد الرفض" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("اكتب سبب الرفض.");
});

test("an approval carries the note the manager typed", async () => {
  let decided: unknown = null;
  server.use(
    http.get("/api/v1/chart/undo-requests/", () => HttpResponse.json({ results: [row(1, true)] })),
    http.post("/api/v1/chart/undo-requests/1/decide/", async ({ request }) => {
      decided = await request.json();
      return HttpResponse.json({ ...row(1, true), status: "approved" });
    }),
  );
  renderApp("/undos");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "رفض" }));
  await user.type(screen.getByLabelText("سبب الرفض"), "اتأكدت من الدكتور");
  await user.click(await screen.findByRole("button", { name: "اعتماد" }));
  await waitFor(() => expect(decided).toEqual({ decision: "approve", note: "اتأكدت من الدكتور" }));
});

test("the requester can take their own request back", async () => {
  let cancelled = false;
  server.use(
    http.get("/api/v1/chart/undo-requests/", () =>
      HttpResponse.json({ results: [row(3, false, { id: manager.id, name: manager.full_name })] }),
    ),
    http.post("/api/v1/chart/undo-requests/3/cancel/", () => {
      cancelled = true;
      return HttpResponse.json({ ...row(3, false), status: "cancelled" });
    }),
  );
  renderApp("/undos");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "سحب الطلب" }));
  await waitFor(() => expect(cancelled).toBe(true));
});
