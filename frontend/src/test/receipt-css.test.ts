import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/** The barcode is an SVG sized in millimetres (0.25 mm per module). A CSS rule that sets its
 *  height, width or a background would rescale or hide it: it printed 14 mm wide once. */
describe("receipt barcode css", () => {
  // vitest runs with css: false, so the file is read as text from the frontend root
  const css = readFileSync(resolve(process.cwd(), "src/styles/invoice.css"), "utf8");
  const rules = [...css.matchAll(/([^{}]*\.receipt__barcode[^{}]*)\{([^{}]*)\}/g)];
  it("has rules for the barcode, and none of them sets width, height or a background", () => {
    expect(css.length, "css loaded").toBeGreaterThan(1000);
    expect(rules.length).toBeGreaterThan(0);
    for (const [, sel, body] of rules) {
      expect(body, sel).not.toMatch(/(^|[;\s])(width|height|min-width|min-height|background[a-z-]*)\s*:/);
    }
  });
});
