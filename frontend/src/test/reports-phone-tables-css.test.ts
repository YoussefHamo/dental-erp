import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/** The sweep at 360 and 390 found the reports money tables 112px past their card at 390 and 128px
 *  of sideways scroll inside the wrap: a total the reader has to scroll sideways to read is not a
 *  total they read (hosting, 7 Dec). jsdom has no layout, so this asserts the rules that make the
 *  phone layout. The proof that they work is the render at 360 and 390. */
const block = (css: string, query: string) => {
  const start = css.indexOf(query);
  if (start < 0) return "";
  const open = css.indexOf("{", start);
  let depth = 0;
  for (let i = open; i < css.length; i += 1) {
    if (css[i] === "{") depth += 1;
    if (css[i] === "}") {
      depth -= 1;
      if (depth === 0) return css.slice(start, i + 1);
    }
  }
  return css.slice(start);
};

describe("the reports tables on a phone", () => {
  const reports = readFileSync(resolve(process.cwd(), "src/styles/reports.css"), "utf8");
  const components = readFileSync(resolve(process.cwd(), "src/styles/components.css"), "utf8");

  it("drops the 460px floor that made every total a sideways scroll", () => {
    const phone = block(reports, "@media (max-width: 560px)");
    expect(phone).not.toBe("");
    expect(phone).toMatch(/\.reports__table\s*\{[^}]*min-width:\s*0/);
    expect(phone).toMatch(/\.reports__table\s*\{[^}]*table-layout:\s*fixed/);
    // The wrap stops being a scroller on a phone: nothing is hidden off the edge of the card.
    expect(phone).toMatch(/\.reports__table-wrap\s*\{[^}]*overflow-x:\s*visible/);
  });

  it("keeps a width for the figure columns, so the numbers stay whole", () => {
    const phone = block(reports, "@media (max-width: 560px)");
    // Column 2 is the procedure count; every column after it is money.
    expect(phone).toMatch(/\.reports__table th:nth-child\(n \+ 3\)/);
    expect(phone).toMatch(/\.reports__table td\.num[^}]*white-space:\s*nowrap/);
    // The name column is the one that wraps, never a figure.
    expect(phone).toMatch(/\.reports__table th,\s*\n?\s*\.reports__table td\s*\{[^}]*white-space:\s*normal/);
  });

  it("lets a status pill wrap instead of pushing its table past the card", () => {
    // "متعاقدة (نشطة)" is one unbreakable word: in a 43px column it was the last 12px of the
    // companies table, and the table could not fit its card until the pill could wrap.
    const phone = block(components, "@media (max-width: 560px)");
    expect(phone).toMatch(/\.lines-scroll > \.lines \.pill\s*\{[^}]*white-space:\s*normal/);
  });

  it("tightens the gutter of the money tables that only just overflowed", () => {
    const phone = block(components, "@media (max-width: 560px)");
    expect(phone).not.toBe("");
    expect(phone).toMatch(/\.lines-scroll > \.lines th,\s*\n?\s*\.lines-scroll > \.lines td\s*\{[^}]*padding-inline:\s*4px/);
  });
});
