/** الإشعارات as cards: each notice is its own item with the title, the reason and the time apart,
 *  unread differs from read, one notice can be marked read, all can, and an empty list says so. */

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { notificationIcon } from "../features/notifications/notice";

import { HttpResponse, http, receptionMe, server } from "./server";
import { renderApp } from "./render";

const me = { ...receptionMe, permissions: ["patients.read", "appointments.read"] };

const notice = (id: number, read: boolean, title: string, kind = "undo_requested") => ({
  id,
  kind,
  title_ar: title,
  body_ar: "منى عبد الله طلبت التراجع عن حشو للمريض نورهان سيد. السبب: خطأ في السن",
  object_type: "chart.UndoRequest",
  object_id: String(id),
  created_at: "2026-12-06T21:15:00+02:00",
  read,
});

beforeEach(() => {
  server.use(http.get("/api/v1/auth/me/", () => HttpResponse.json(me)));
});

it("draws one card per notice with title, reason and time apart, and unread told from read", async () => {
  server.use(
    http.get("/api/v1/notifications/", () =>
      HttpResponse.json({
        unread: 1,
        results: [notice(2, false, "طلب تراجع عن إجراء مكتمل"), notice(1, true, "اتقبل طلب التراجع", "undo_decided")],
      }),
    ),
  );
  renderApp("/notifications");
  const cards = await screen.findAllByRole("listitem");
  expect(cards).toHaveLength(2);
  const [unread, read] = cards as [HTMLElement, HTMLElement];
  expect(unread).toHaveClass("notif-card--unread");
  expect(read).toHaveClass("notif-card--read");
  // The three parts are separate elements, and the time is its own <time>, not text inside the reason.
  const reason = unread.querySelector(".notif-card__reason") as HTMLElement;
  const time = unread.querySelector("time") as HTMLElement;
  expect(reason.textContent).toContain("خطأ في السن");
  expect(reason.textContent).not.toMatch(/PM|AM|ديسمبر/);
  expect(time).toHaveTextContent("9:15 PM");
  expect(time).toHaveAttribute("datetime", "2026-12-06T21:15:00+02:00");
  // Unread says so in words for a screen reader; read does not; no bell is repeated per row.
  expect(within(unread).getByRole("img", { name: ar["notifications.unread_one"] })).toBeInTheDocument();
  expect(within(read).queryByRole("img", { name: ar["notifications.unread_one"] })).toBeNull();
  expect(document.querySelectorAll('.notif-card use[href$="#ic-bell"]')).toHaveLength(0);
  // Only the unread card offers mark-read.
  expect(within(unread).getByRole("button", { name: ar["notifications.mark_read"] })).toBeInTheDocument();
  expect(within(read).queryByRole("button", { name: ar["notifications.mark_read"] })).toBeNull();
  // The one glass control is the page-head button; a glass control inside a card would be glass
  // on glass. Asserted on the rendered page, so adding one turns this red.
  expect(document.querySelector(".notif-card .btn--glass")).toBeNull();
  expect(document.querySelectorAll(".page-head .btn--glass")).toHaveLength(1);
});

it("marks one notice read from its own button, without opening it", async () => {
  const posted: string[] = [];
  server.use(
    http.get("/api/v1/notifications/", () => HttpResponse.json({ unread: 1, results: [notice(7, false, "طلب تراجع عن إجراء مكتمل")] })),
    http.post("/api/v1/notifications/:id/read/", ({ params }) => {
      posted.push(String(params.id));
      return HttpResponse.json({ id: Number(params.id), read_at: "2026-12-06T21:20:00+02:00" });
    }),
  );
  renderApp("/notifications");
  await userEvent.click(await screen.findByRole("button", { name: ar["notifications.mark_read"] }));
  await waitFor(() => expect(posted).toEqual(["7"]));
  // Still on the page: the button marks, it does not follow the notice's link.
  expect(screen.getByRole("heading", { name: ar["notifications.title"] })).toBeInTheDocument();
});

it("marks every unread notice read in one request, and offers it only while something is unread", async () => {
  let calls = 0;
  let all = [notice(3, false, "ثالث"), notice(2, false, "ثانٍ"), notice(1, true, "أول")];
  server.use(
    http.get("/api/v1/notifications/", () => HttpResponse.json({ unread: all.filter((n) => !n.read).length, results: all })),
    http.post("/api/v1/notifications/read-all/", () => {
      calls += 1;
      all = all.map((n) => ({ ...n, read: true }));
      return HttpResponse.json({ marked: 2 });
    }),
  );
  renderApp("/notifications");
  await userEvent.click(await screen.findByRole("button", { name: ar["notifications.mark_all"] }));
  // One request for the account, not one per drawn row: the header count covers every notice,
  // including the ones past the first page, so a loop over the page cannot clear it.
  await waitFor(() => expect(calls).toBe(1));
  await waitFor(() => expect(screen.queryByRole("button", { name: ar["notifications.mark_all"] })).toBeNull());
  expect(screen.getByText(ar["notifications.none_unread"])).toBeInTheDocument();
});

it("says so when marking all fails, and leaves the button to try again", async () => {
  server.use(
    http.get("/api/v1/notifications/", () => HttpResponse.json({ unread: 1, results: [notice(7, false, "طلب تراجع")] })),
    http.post("/api/v1/notifications/read-all/", () => HttpResponse.json({ error: { code: "server_error", message: "x", field_errors: {}, trace_id: "t" } }, { status: 500 })),
  );
  renderApp("/notifications");
  const button = await screen.findByRole("button", { name: ar["notifications.mark_all"] });
  await userEvent.click(button);
  // A click that did not do its job must not look like one that did.
  expect(await screen.findByRole("alert")).toHaveTextContent(ar["notifications.mark_all_failed"]);
  expect(screen.getByRole("button", { name: ar["notifications.mark_all"] })).toBeEnabled();
  expect(screen.getByText("1 إشعار لم يُقرأ.")).toBeInTheDocument();
});

it("brings older notices in through عرض المزيد instead of stopping at the first page", async () => {
  const page = (cursor: string | null, rows: ReturnType<typeof notice>[]) =>
    HttpResponse.json({ unread: 2, results: rows, next_cursor: cursor });
  server.use(
    http.get("/api/v1/notifications/", ({ request }) => {
      const url = new URL(request.url);
      return url.searchParams.get("cursor") === "c2"
        ? page(null, [notice(1, true, "أقدم إشعار")])
        : page("c2", [notice(2, false, "الأحدث")]);
    }),
  );
  renderApp("/notifications");
  expect(await screen.findByText("الأحدث")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: ar["notifications.more"] }));
  expect(await screen.findByText("أقدم إشعار")).toBeInTheDocument();
  // The older page arrives without the newest one disappearing.
  expect(screen.getByText("الأحدث")).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByRole("button", { name: ar["notifications.more"] })).toBeNull());
});

it("says so when there is nothing, with a hint", async () => {
  server.use(http.get("/api/v1/notifications/", () => HttpResponse.json({ unread: 0, results: [] })));
  renderApp("/notifications");
  expect(await screen.findByText(ar["notifications.empty"])).toBeInTheDocument();
  expect(screen.getByText(ar["notifications.empty_hint"])).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: ar["notifications.mark_all"] })).toBeNull();
});

it("gives an icon only to a kind that says something", () => {
  const row = (kind: string) => ({ ...notice(1, false, "x", kind) });
  expect(notificationIcon(row("undo_requested"))).toBe("history");
  expect(notificationIcon(row("undo_applied"))).toBe("shield");
  expect(notificationIcon(row("something_new"))).toBeNull();
});
