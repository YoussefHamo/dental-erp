import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach } from "vitest";

import { server } from "./server";

// The clinic runs in Cairo: pin the process timezone so a test that formats a date does not
// depend on the machine (or the runner) it runs on.
process.env.TZ = "Africa/Cairo";


const unhandled: string[] = [];
beforeAll(() => {
  server.listen();
  server.events.on("request:unhandled", ({ request }) => {
    unhandled.push(`${request.method} ${request.url}`);
  });
});
// Start every test with an empty list, so a stray request is blamed on the test that made it.
beforeEach(() => {
  unhandled.length = 0;
});
afterEach(async () => {
  cleanup();
  // Let requests already in flight reach this test's handlers before they are reset.
  await new Promise((resolve) => setTimeout(resolve, 50));
  server.resetHandlers();
  window.sessionStorage.clear();
  // A request with no mock means the test is not isolated from the network.
  if (unhandled.length) throw new Error(`Unmocked requests: ${unhandled.splice(0).join(", ")}`);
});
afterAll(() => server.close());
