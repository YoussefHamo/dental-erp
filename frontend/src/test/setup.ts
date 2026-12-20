import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach } from "vitest";

import { server } from "./server";

process.env.TZ = "Africa/Cairo";

const unhandled: string[] = [];
beforeAll(() => {
  server.listen();
  server.events.on("request:unhandled", ({ request }) => {
    unhandled.push(`${request.method} ${request.url}`);
  });
});
beforeEach(() => {
  unhandled.length = 0;
});
afterEach(async () => {
  cleanup();
  await new Promise((resolve) => setTimeout(resolve, 20));
  server.resetHandlers();
  window.sessionStorage.clear();
  if (unhandled.length) throw new Error(`Unmocked requests: ${unhandled.splice(0).join(", ")}`);
});
afterAll(() => server.close());
