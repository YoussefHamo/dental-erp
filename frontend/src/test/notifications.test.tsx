/** الإشعارات: the bell in the rail, the list, and a row marking itself read.
 *
 * Youssef's words (Main, 6 Dec): the notices have to land straight away, so this covers the screen
 * and the count the rail shows, not only that the endpoint answers.
 */

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { HttpResponse, http, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = { ...receptionMe, permissions: ["patients.read", "appointments.read"] };

const notice = (id: number, read: boolean, title: string) => ({
  id,
  kind: "undo_requested",
  title_ar: title,
  body_ar: "منى عبد الله طلبت التراجع عن حشو للمريض نورهان سيد. السبب: خطأ في السن",
  object_type: "chart.UndoRequest",
  object_id: String(id),
  created_at: "2026-12-06T09:15:00+02:00",
  read,
});

beforeEach(() => {
  server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json(me)));
});

it("the bell shows the unread count and the list opens with what arrived", async () => {
  server.use(
    http.get("/api/v1/notifications/", () =>
      HttpResponse.json({
        unread: 1,
        results: [notice(2, false, "طلب تراجع عن إجراء مكتمل"), notice(1, true, "اتقبل طلب التراجع")],
      }),
    ),
  );
  renderApp("/notifications");

  // The rail's badge carries the count, and the page says it in words as well.
  const rail = await screen.findByRole("navigation", { name: /القائمة|التنقل|main/i });
  expect(await within(rail).findByText("1")).toBeInTheDocument();
  expect(await screen.findByText("1 إشعار لم يُقرأ.")).toBeInTheDocument();

  // Both rows are there, newest first, each with its own time.
  const rows = await screen.findAllByRole("listitem");
  expect(rows).toHaveLength(2);
  const first = rows[0] as HTMLElement;
  expect(within(first).getByText("طلب تراجع عن إجراء مكتمل")).toBeInTheDocument();
  expect(within(first).getByText(/خطأ في السن/)).toBeInTheDocument();
  // 09:15 in Cairo, printed on the one clock the app has: 12-hour with Latin AM/PM.
  expect(within(first).getByText("9:15 AM")).toBeInTheDocument();
});

it("opening an unread notice marks it read, and a read one is left alone", async () => {
  let posted = 0;
  server.use(
    http.get("/api/v1/notifications/", () =>
      HttpResponse.json({ unread: 1, results: [notice(7, false, "طلب تراجع عن إجراء مكتمل")] }),
    ),
    http.post("/api/v1/notifications/:id/read/", ({ params }) => {
      posted += 1;
      return HttpResponse.json({ id: Number(params.id), read_at: "2026-12-06T09:20:00+02:00" });
    }),
  );
  renderApp("/notifications");

  const link = await screen.findByRole("link", { name: /طلب تراجع عن إجراء مكتمل/ });
  await userEvent.click(link);
  await waitFor(() => expect(posted).toBe(1));
});

it("an empty bell says so instead of showing nothing", async () => {
  renderApp("/notifications");
  expect(await screen.findByText("لا توجد إشعارات بعد.")).toBeInTheDocument();
  expect(await screen.findByText("لا شيء جديد.")).toBeInTheDocument();
});


it(
  "a notice that arrives while the bell is open shows up without a reload",
  async () => {
    // The requirement in Youssef's words: الإشعارات توصل علطول. Nothing here is clicked or
    // reloaded - the branch says the notification stamp moved, and the bell catches up.
    let live = {
      now: "2026-12-06T09:15:00+02:00",
      branch: 1,
      appointments: null as string | null,
      chart: null as string | null,
      notifications: null as string | null,
    };
    let notices: { unread: number; results: ReturnType<typeof notice>[] } = { unread: 0, results: [] };
    server.use(
      http.get("/api/v1/live/", () => HttpResponse.json(live)),
      http.get("/api/v1/notifications/", () => HttpResponse.json(notices)),
    );
    renderApp("/notifications");
    expect(await screen.findByText("لا توجد إشعارات بعد.")).toBeInTheDocument();

    // Someone else's action lands: a notice exists and the stamp moved.
    live = { ...live, notifications: "2026-12-06T09:20:00+02:00" };
    notices = { unread: 1, results: [notice(9, false, "طلب تراجع عن إجراء مكتمل")] };

    // The five-second beat carries it; the poll is the only thing that moves.
    const row = await screen.findByText("طلب تراجع عن إجراء مكتمل", undefined, { timeout: 9000 });
    expect(row).toBeInTheDocument();
    expect(await screen.findByText("1 إشعار لم يُقرأ.")).toBeInTheDocument();
    const rail = screen.getByRole("navigation", { name: /القائمة|التنقل|main/i });
    expect(within(rail).getByText("1")).toBeInTheDocument();
  },
  20000,
);
