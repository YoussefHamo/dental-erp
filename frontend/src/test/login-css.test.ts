import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/** The login card is a fixed 424px form column beside the brand panel, and the card clips its
 *  overflow. On a phone the column did not fit the card, so the fields and the button ran past
 *  its edge and the typed text was cut. The narrow rule keeps the form in one column and drops
 *  the brand panel (a poster) instead of clipping it. */
describe("login css at phone widths", () => {
  // vitest runs with css: false, so the file is read as text from the frontend root
  const css = readFileSync(resolve(process.cwd(), "src/styles/login.css"), "utf8");

  it("has a 720px rule that makes the card one column and hides the brand panel", () => {
    const narrow = [...css.matchAll(/@media\s*\(max-width:\s*720px\)\s*\{([\s\S]*?)\n\}/g)]
      .map(([, body]) => body)
      .join("\n");
    expect(narrow, "no max-width: 720px block in login.css").not.toBe("");
    expect(narrow).toMatch(/\.login\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
    expect(narrow).toMatch(/\.login__brand\s*\{[^}]*display:\s*none/);
  });
});
