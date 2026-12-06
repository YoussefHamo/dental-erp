import { describe, expect, it } from "vitest";

import { currentShift } from "../features/billing/api";
import { http as client } from "../lib/http";
import { http as net, HttpResponse, server } from "./server";

/** An empty body is an answer, not a broken response.
 *
 * The live server answers `/api/v1/shifts/current/` with 200 and nothing in the body when no shift
 * is open. `res.json()` threw on that, the query went to error, and the open-shift form disappeared
 * behind a load failure - which is how the error sweep was rolled back on 7 Dec. The fix lives in the
 * one place that parses responses so no other endpoint that returns a null object can bite the same
 * way, and these are the three shapes it has to tell apart: no body, a null object, a real object.
 */
describe("http body parsing", () => {
  it("reads a 200 with an empty body as nothing, not as a failure", async () => {
    server.use(net.get("/api/v1/empty-thing/", () => HttpResponse.text("", { status: 200 })));
    await expect(client.get<{ id: number } | null>("/empty-thing/")).resolves.toBeNull();
  });

  it("still reads a 204 as nothing, and as null because a query refuses undefined", async () => {
    server.use(net.get("/api/v1/no-content/", () => new HttpResponse(null, { status: 204 })));
    await expect(client.get<null>("/no-content/")).resolves.toBeNull();
  });

  it("still parses a real body", async () => {
    server.use(net.get("/api/v1/real-thing/", () => HttpResponse.json({ id: 7 })));
    await expect(client.get<{ id: number }>("/real-thing/")).resolves.toEqual({ id: 7 });
  });

  it("reads a JSON null as null, which is the answer the server means", async () => {
    server.use(net.get("/api/v1/null-thing/", () => HttpResponse.json(null)));
    await expect(client.get<{ id: number } | null>("/null-thing/")).resolves.toBeNull();
  });

  it("does not swallow a body that is not JSON", async () => {
    // A half-written or proxied response must still fail loudly; only an empty body is an answer.
    server.use(net.get("/api/v1/broken-thing/", () => HttpResponse.text("<html>oops", { status: 200 })));
    await expect(client.get("/broken-thing/")).rejects.toThrow();
  });
});

it("hands the shift screen null, not undefined, whichever way the server says no shift is open", async () => {
  // `api.currentShift` is typed `Shift | null`, and that has to stay true: the server now answers
  // 204 and used to answer an empty 200, and both must land on the same one value (Main, 7 Dec).
  server.use(net.get("/api/v1/shifts/current/", () => new HttpResponse(null, { status: 204 })));
  await expect(currentShift(1)).resolves.toBeNull();
});
