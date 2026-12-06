import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/** At phone width the invoice banner was one flex row that could not fit: the invoice number
 *  wrapped over the patient's name and the void button was pushed off the left edge (Main, 7 Dec).
 *  jsdom has no layout, so this asserts the rule that makes it stack; the proof that it works is
 *  the render at 360, 390 and 1280, which no unit test here can stand in for. */
describe("invoice banner on a phone", () => {
  const css = readFileSync(resolve(process.cwd(), "src/styles/invoice.css"), "utf8");
  const start = css.indexOf("@media (max-width: 720px)");
  // the whole media block: brace-matched from its opening brace, so every rule inside is covered
  const open = start === -1 ? -1 : css.indexOf("{", start);
  let depth = 0;
  let end = -1;
  for (let i = open; open !== -1 && i < css.length; i += 1) {
    if (css[i] === "{") depth += 1;
    if (css[i] === "}") {
      depth -= 1;
      if (depth === 0) { end = i + 1; break; }
    }
  }
  const phone = start === -1 ? "" : css.slice(start, end);

  it("stacks the banner at phone width instead of holding one row", () => {
    expect(start, "the phone breakpoint is in the file").toBeGreaterThan(-1);
    expect(phone).toMatch(/\.inv-banner\s*\{[^}]*flex-wrap:\s*wrap/);
    // the patient gets the whole line, so a long name cannot be written over
    expect(phone).toMatch(/\.inv-banner__patient\s*\{[^}]*flex:\s*1 1 100%/);
    // and the facts get their own line, with the inline rules turned into a line above them
    expect(phone).toMatch(/\.inv-banner__facts\s*\{[^}]*flex:\s*1 1 100%/);
    expect(phone).toMatch(/\.inv-banner__facts\s*\{[^}]*border-inline:\s*0/);
    // long words wrap inside their own line rather than over a neighbour
    expect(phone).toMatch(/\.inv-banner__name\s*\{[^}]*overflow-wrap:\s*anywhere/);
    // the action keeps its place and stays on screen
    expect(phone).toMatch(/\.inv-banner\s+\.btn\s*\{[^}]*margin-inline-start:\s*auto/);
  });
});
