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

  it("drops the fixed column plan that painted one cell over the next", () => {
    // Five columns need 384px at the phone type size and the card gives the table 302px at 360:
    // a fixed plan can only fit them by drawing إجراءات over الإجمالي, which is what it did, and by
    // running the totals row over itself (360 and 390, 7 Dec).
    const phone = block(reports, "@media (max-width: 560px)");
    expect(phone).not.toBe("");
    expect(phone).not.toMatch(/table-layout:\s*fixed/);
    expect(phone).not.toMatch(/nth-child\(n \+ 3\)/);
    // The wrap stops being a scroller on a phone: nothing is hidden off the edge of the card.
    expect(phone).toMatch(/\.reports__table-wrap\s*\{[^}]*overflow-x:\s*visible/);
  });

  it("puts the four figures in a square, and a cell takes the width of its own label and figure", () => {
    const phone = block(reports, "@media (max-width: 560px)");
    expect(phone).toMatch(/\.reports__table tbody tr,\s*\n?\s*\.reports__table tfoot tr\s*\{[^}]*display:\s*grid/);
    // Two columns, each as wide as its widest label and figure: content decides, so nothing is
    // squeezed below its own words the way the header was.
    expect(phone).toMatch(/grid-template-columns:\s*max-content minmax\(max-content, 1fr\)/);
    // The name, and the totals row's own name, take a full line above the square.
    expect(phone).toMatch(/grid-column:\s*1 \/ -1/);
    expect(phone).toMatch(/\.reports__table thead\s*\{\s*display:\s*none/);
  });

  it("draws one divider across the row, not a segment under each column", () => {
    // The shared .table rule gives every cell a bottom border; in the stacked row those borders show
    // as two segments of different lengths instead of one rule (reviewer, 7 Dec).
    const phone = block(reports, "@media (max-width: 560px)");
    expect(phone).toMatch(
      /\.reports__table tbody td,\s*\n?\s*\.reports__table tfoot th\s*\{\s*border-block-end:\s*0/,
    );
    // and the one rule that is drawn comes from the name cell, which spans the row: a border on the
    // row itself does not paint once the table is a block
    expect(phone).toMatch(
      /\.reports__table tbody td:nth-child\(1\),[\s\S]{0,240}border-block-start:\s*1px solid/,
    );
  });

  it("takes its space and its type from the tokens, as the design rules require", () => {
    // ui-ux-pro rule 1 and arabic-rtl-ui rule 2: every space, size and weight comes from tokens.css,
    // and spacing is written on logical sides. A hairline border is the one raw px the system keeps.
    const phone = block(reports, "@media (max-width: 560px)");
    const space = [...phone.matchAll(/(?:padding|gap)[a-z-]*:\s*([^;]+);/g)].map((m) => (m[1] ?? "").trim());
    const type = [...phone.matchAll(/font-size:\s*([^;]+);/g)].map((m) => (m[1] ?? "").trim());
    expect(space.length).toBeGreaterThan(0);
    expect(type.length).toBeGreaterThan(0);
    // a bare 0 is the absence of a value, not a dimension
    expect(space.filter((v) => v !== "0" && !v.startsWith("var("))).toEqual([]);
    expect(type.filter((v) => !v.startsWith("var("))).toEqual([]);
    // and the spacing is written on logical sides, so it mirrors with the language
    expect(phone).toMatch(/padding-block:\s*var\(--space-2\)/);
    expect(phone).toMatch(/padding-inline:\s*var\(--space-1\)/);
  });

  it("carries every column's name on the cells, because the header row is gone", () => {
    const page = readFileSync(resolve(process.cwd(), "src/pages/ReportsPage.tsx"), "utf8");
    const labels = new Set(
      [...page.matchAll(/data-label=\{t\("(reports\.col\.[a-z_]+)"\)\}/g)].map((m) => m[1]),
    );
    expect(labels).toEqual(
      new Set([
        "reports.col.procedures",
        "reports.col.gross",
        "reports.col.patient",
        "reports.col.company",
      ]),
    );
    const phone = block(reports, "@media (max-width: 560px)");
    expect(phone).toMatch(/content:\s*attr\(data-label\)/);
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
