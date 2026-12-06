import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const css = readFileSync(resolve(process.cwd(), "src/styles/notifications.css"), "utf8");
const tokens = readFileSync(resolve(process.cwd(), "src/styles/tokens.css"), "utf8");

describe("the notifications glass", () => {
  it("falls back to a solid surface without backdrop blur and under reduced transparency", () => {
    expect(css).toContain("@supports not (backdrop-filter: blur(1px))");
    expect(css).toContain("@media (prefers-reduced-transparency: reduce)");
    expect(css).toContain("@media (prefers-reduced-motion: reduce)");
  });
  it("uses tokens only: no raw colour, and the glass tokens are documented with their contrast", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/rgba?\(/);
    expect(tokens).toContain("--glass-card-fill:");
    expect(tokens).toMatch(/muted 5\.24:1/);
  });
  it("is logical-property only", () => {
    expect(css).not.toMatch(/\b(margin|padding)-(left|right)\b|(^|[\s;{])(left|right)\s*:/m);
  });
  it("keeps the blur light enough for text and never stacks a glass control inside a glass card", () => {
    expect(tokens).toMatch(/--glass-card-blur:\s*12px/);
    expect(css).not.toContain("btn--glass");
  });
});
