import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/** At 390 the invoice kept its desk layout: a 328px side column left the main column about 2px, so
 *  the lines table ran under the summary card and the payments table was cut at its card edge
 *  (hosting and reviewer, 7 Dec). jsdom has no layout, so this asserts the rules that make the phone
 *  layout; the proof that they work is the render at 360, 390 and 1280, which no unit test can
 *  stand in for. */
describe("the invoice on a phone", () => {
  const css = readFileSync(resolve(process.cwd(), "src/styles/invoice.css"), "utf8");

  // Every phone block in the file, joined: the banner has one, the tables have another, and a rule
  // may live in either without this test caring which.
  const phone = css
    .split("@media (max-width: 720px)")
    .slice(1)
    .map((tail) => {
      const open = tail.indexOf("{");
      let depth = 0;
      for (let i = open; i < tail.length; i += 1) {
        if (tail[i] === "{") depth += 1;
        if (tail[i] === "}") {
          depth -= 1;
          if (depth === 0) return tail.slice(0, i + 1);
        }
      }
      return tail;
    })
    .join("\n");

  it("stacks the invoice into one column instead of a 328px side beside it", () => {
    expect(phone).toMatch(/\.inv\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
  });

  it("lets the page scroll the invoice instead of squeezing it into the frame", () => {
    // As a flex child with min-height 0 the grid was sized to the frame, not to its content.
    expect(phone).toMatch(/\.inv\s*\{[^}]*flex:\s*none/);
    expect(phone).toMatch(/\.inv\s*\{[^}]*height:\s*auto/);
  });

  it("drops the four line columns a cashier can do without, and keeps the net", () => {
    const hidden = phone.match(/\.lines__[^{]*\{[^}]*display:\s*none/);
    expect(hidden, "a rule hides line columns on a phone").not.toBeNull();
    for (const cls of [".lines__idx", ".lines__disc", ".lines__gross", ".lines__price"]) {
      expect(phone).toContain(cls);
    }
    // the net column keeps a real width: it is what a discount did to the line
    expect(phone).toMatch(/\.lines th:nth-child\(8\)[^{]*\{[^}]*width:/);
  });

  it("keeps a long procedure name inside its cell", () => {
    expect(phone).toMatch(/\.lines\s*\{[^}]*table-layout:\s*fixed/);
    expect(phone).toMatch(/\.lines__proc\s*\{[^}]*overflow-wrap:\s*anywhere/);
  });

  it("puts the payment block and its fields in one column", () => {
    expect(phone).toMatch(/\.pay__body\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
    expect(phone).toMatch(/\.pay__row\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
  });
});
