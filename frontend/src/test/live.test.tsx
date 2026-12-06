/** The live signal tells a screen when to refetch, and only then.
 *
 * Main, 6 Dec: the point is that a screen refetches only what the answer says changed, and that
 * the first answer changes nothing. These tests drive the hook's comparison directly instead of
 * waiting on the five-second beat.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";

import { useLiveSignal } from "../lib/live";
import { http, HttpResponse, server } from "./server";

const quiet = { appointments: null, chart: null, notifications: null };

function wrapper(qc: QueryClient) {
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { qc, ...renderHook(() => useLiveSignal(1), { wrapper: wrapper(qc) }) };
}

it("the first answer is the baseline and moves nothing", async () => {
  server.use(
    http.get("/api/v1/live/", () =>
      HttpResponse.json({ now: "", branch: 1, appointments: "2026-12-06T09:00:00Z", chart: null, notifications: null }),
    ),
  );
  const { qc, result } = mount();
  await waitFor(() => expect(qc.getQueryData(["live", 1, 0])).toBeTruthy());
  expect(result.current).toEqual({ appointments: 0, chart: 0, notifications: 0 });
});

it("a moved stamp counts once, and the others stay still", async () => {
  let body = { now: "", branch: 1, ...quiet } as Record<string, unknown>;
  server.use(http.get("/api/v1/live/", () => HttpResponse.json(body)));
  const { qc, result } = mount();
  // Wait for the first answer itself: that is the baseline the hook compares against.
  await waitFor(() => expect(qc.getQueryData(["live", 1, 0])).toBeTruthy());
  expect(result.current).toEqual({ appointments: 0, chart: 0, notifications: 0 });

  body = { now: "", branch: 1, ...quiet, appointments: "2026-12-06T09:00:00Z" };
  await act(async () => {
    await qc.refetchQueries({ queryKey: ["live", 1, 0] });
  });
  await waitFor(() => expect(result.current).toEqual({ appointments: 1, chart: 0, notifications: 0 }));

  // The same answer again is not a change.
  await act(async () => {
    await qc.refetchQueries({ queryKey: ["live", 1, 0] });
  });
  expect(result.current.appointments).toBe(1);

  // A different thing moving counts on its own.
  body = { now: "", branch: 1, ...quiet, appointments: "2026-12-06T09:00:00Z", chart: "2026-12-06T09:05:00Z" };
  await act(async () => {
    await qc.refetchQueries({ queryKey: ["live", 1, 0] });
  });
  await waitFor(() => expect(result.current).toEqual({ appointments: 1, chart: 1, notifications: 0 }));
});
