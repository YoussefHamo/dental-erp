import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";

import { server } from "./server";

const unhandled: string[] = [];
beforeAll(() => {
  server.listen();
  server.events.on("request:unhandled", ({ request }) => {
    unhandled.push(`${request.method} ${request.url}`);
  });
});
afterEach(() => {
  cleanup();
  server.resetHandlers();
  window.sessionStorage.clear();
  // A request with no mock means the test is not isolated from the network.
  if (unhandled.length) throw new Error(`Unmocked requests: ${unhandled.splice(0).join(", ")}`);
});
afterAll(() => server.close());
