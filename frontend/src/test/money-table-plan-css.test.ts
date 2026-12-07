import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";

/** One plan for the money tables, declared by the tables that want it. It exists because the
 *  invoice's column plan was applied to every `.lines` table on a phone, which is why the approvals
 *  amount column came out narrower than the figure in it and two numbers were drawn on top of each
 *  other (hosting, 7 Dec). jsdom has no layout: this pins the rules, the renders prove them. */
const components = readFileSync(resolve(process.cwd(), "src/styles/components.css"), "utf8");
const invoice = readFileSync(resolve(process.cwd(), "src/styles/invoice.css"), "utf8");

const block = (css: string, query: string, from = 0) => {
  const start = css.indexOf(query, from);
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

/** Every rule selector in a stylesheet, with its declaration body. */
const rules = (css: string) =>
  [...css.matchAll(/([^{}@]+)\{([^{}]*)\}/g)].map((m) => ({ sel: (m[1] ?? "").trim(), body: m[2] ?? "" }));

describe("the money table plan", () => {
  const phone = block(components, "@media (max-width: 560px)");

  it("is declared, not inherited: the phone rules name .money-table", () => {
    expect(phone).toMatch(/\.lines\.money-table/);
    expect(phone).toMatch(/\.lines\.money-table[^{]*\{[^}]*font-size:\s*11\.5px/);
    expect(phone).toMatch(/\.lines\.money-table thead th,\s*\n?\s*\.lines\.money-table tbody td\s*\{[^}]*white-space:\s*normal/);
  });

  it("breaks a long word but never lets a column shrink to one character", () => {
    // `anywhere` makes a column's minimum width one character; the approvals table collapsed into
    // columns a letter wide because of it (sweep, 7 Dec).
    const bodies = rules(components)
      .filter((r) => r.sel.includes(".lines.money-table tbody td"))
      .map((r) => r.body);
    expect(bodies.some((body) => /overflow-wrap:\s*break-word/.test(body))).toBe(true);
    expect(bodies.some((body) => /overflow-wrap:\s*anywhere/.test(body))).toBe(false);
  });

  it("keeps a figure and a date one token", () => {
    expect(phone).toMatch(/\.lines\.money-table \.num[\s\S]{0,120}white-space:\s*nowrap/);
  });
});

describe("no money table silently inherits another table's plan", () => {
  it("no bare .lines rule lays the table out on a phone", () => {
    // The failure this pins: a rule that sizes every `.lines` table means the next money table to
    // arrive gets a column plan nobody chose for it.
    for (const { sel, body } of rules(components)) {
      if (!/(^|,)\s*\.lines\s*(\{|,)/.test(`${sel},`)) continue;
      expect(`${sel} ${body}`).not.toMatch(/table-layout:\s*fixed/);
    }
  });

  it("the invoice's own column plan is scoped to the invoice", () => {
    const fixed = rules(invoice).filter((r) => /table-layout:\s*fixed/.test(r.body));
    expect(fixed.length).toBeGreaterThan(0);
    for (const rule of fixed) expect(rule.sel).toMatch(/\.inv \.lines/);
    for (const { sel } of rules(invoice)) {
      if (!/nth-child\(\d\)/.test(sel)) continue;
      expect(sel).toMatch(/\.inv \.lines/);
    }
  });

  it("a desk-only floor cannot win on a phone", () => {
    // .table-scroll .lines { min-width: 460px } sat after the phone block, so it held at 360 and
    // gave a 5-column drawer table 460px inside a 340px card (sweep, 7 Dec).
    const floor = rules(invoice).find((r) => /min-width:\s*460px/.test(r.body));
    expect(floor).toBeDefined();
    const desk = block(invoice, "@media (min-width: 721px)");
    expect(desk).toContain(floor?.sel ?? "");
  });
});

describe("nothing on a money screen is cut mid-token at rest", () => {
  const phone = block(components, "@media (max-width: 560px)");

  it("a card that scrolls shows an edge, so a half value cannot read as a value", () => {
    expect(phone).toMatch(/\.lines-scroll,\s*\n?\s*\.table-scroll\s*\{[\s\S]*?background-attachment:\s*local,\s*local,\s*scroll,\s*scroll/);
  });

  it("a table that hides its header row puts the header's words on the cells", () => {
    // إجراءات was cut to إجراءا in a 38px header at 360, because the column was fixed narrower than
    // the word and a fixed width beats content. Where the header row goes away, the label rides on
    // the cell and the cell takes its own width, so the same word cannot be cut the same way.
    const reports = readFileSync(resolve(process.cwd(), "src/styles/reports.css"), "utf8");
    const phone = block(reports, "@media (max-width: 560px)");
    expect(phone).not.toBe("");
    expect(phone).toMatch(/\.reports__table thead\s*\{\s*display:\s*none/);
    expect(phone).toMatch(/td\[data-label\]::before[^{]*\{[^}]*content:\s*attr\(data-label\)/);
    // and the cell is never squeezed below its own label and figure: the columns are max-content,
    // so the content decides the width and no fixed plan can win over it
    expect(phone).toMatch(/grid-template-columns:\s*max-content minmax\(max-content, 1fr\)/);
    expect(phone).not.toMatch(/table-layout:\s*fixed/);
  });

  it("a figure is never shortened with an ellipsis", () => {
    for (const { sel, body } of rules(components)) {
      if (!/money-table|\.cell-num|\.num\b/.test(sel)) continue;
      expect(`${sel} ${body}`).not.toMatch(/text-overflow:\s*ellipsis/);
      expect(`${sel} ${body}`).not.toMatch(/overflow:\s*hidden/);
    }
  });

  it("a table that cannot fit declares the row layout, and needs no CSS of its own", () => {
    const shared = rules(components).filter((r) => r.sel.includes(".money-table--rows"));
    expect(shared.some((r) => /flex-wrap:\s*wrap/.test(r.body))).toBe(true);
    expect(shared.some((r) => r.sel === ".lines.money-table--rows thead" && /display:\s*none/.test(r.body))).toBe(true);
    // Every table that wants the shape declares the class in its markup.
    for (const file of [
      "src/features/billing/pages/InvoiceListPage.tsx",
      "src/features/insurance/pages/ApprovalsPage.tsx",
      "src/features/billing/pages/ShiftReviewPage.tsx",
      "src/features/billing/pages/ShiftReviewDetailPage.tsx",
    ]) {
      expect(readFileSync(resolve(process.cwd(), file), "utf8")).toContain("money-table--rows");
    }
    // And no per-table rule repeats the layout: a fifth table declaring the class gets it for free.
    for (const table of ["invoice-list", "approvals__queue", "shift-list", "drawer-methods"]) {
      const own = rules(components).filter((r) => r.sel.includes(`.${table} `) || r.sel.includes(`.${table},`));
      for (const rule of own) {
        expect(`${rule.sel} ${rule.body}`).not.toMatch(/flex-wrap|display:\s*flex|border-block-end/);
      }
    }
  });

  it("the table whose first column is a company name says so", () => {
    expect(phone).toMatch(/\.approvals__batches[^{]*\{[^}]*min-width:\s*0/);
  });
});

/** The pages that put their table in the row layout. A money figure on one of them is printed by
 *  `formatEgp`, the one formatter the app uses: the approvals queue printed 1200.00 next to a batch
 *  table that printed 4,200.00, because that table formatted the number itself (Main, 7 Dec). This
 *  is a source guard, not a render: the render is proven in approvals.test.tsx. */
const moneyTablePages = [
  "src/features/insurance/pages/ApprovalsPage.tsx",
  "src/features/billing/pages/InvoiceListPage.tsx",
  "src/features/billing/pages/ShiftReviewPage.tsx",
  "src/features/billing/pages/ShiftReviewDetailPage.tsx",
].map((path) => ({ path, src: readFileSync(resolve(process.cwd(), path), "utf8") }));

const MONEY_FIELDS = [
  "requested_amount",
  "approved_amount",
  "claimed",
  "expected_cash",
  "counted_cash",
  "total",
  "paid",
  "remaining",
];

describe("a money table's figure goes through the shared money formatter", () => {
  it.each(moneyTablePages)("$path imports formatEgp", ({ src }) => {
    expect(src).toMatch(/import \{[^}]*\bformatEgp\b[^}]*\} from "[^"]*money"/);
  });

  it.each(moneyTablePages)("$path never prints a raw money field into JSX", ({ src }) => {
    // a bare `{row.requested_amount}` is a number formatted by the browser; `{formatEgp(row.x)}` is not
    const bare = [...src.matchAll(/\{\s*([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\s*\}/g)]
      .map((m) => m[1] ?? "")
      .filter((expr) => MONEY_FIELDS.includes(expr.split(".").pop() ?? ""));
    expect(bare).toEqual([]);
  });
});

/** A money component is a file that formats money: it calls `formatEgp`. A figure built with
 *  `toFixed` is a string that looks like money and is not grouped like the rest of the app, and the
 *  approvals page had four of them beside properly formatted figures (reviewer + Main, 7 Dec). */
const moneyComponents = readdirSync(resolve(process.cwd(), "src"), { recursive: true, encoding: "utf8" })
  .filter((file) => file.endsWith(".ts") || file.endsWith(".tsx"))
  .filter((file) => !file.startsWith("test/") && !file.startsWith("test\\"))
  .map((file) => ({
    path: file,
    src: readFileSync(resolve(process.cwd(), "src", file), "utf8"),
  }))
  .filter((file) => /\bformatEgp\b/.test(file.src));

describe("no money component formats a figure by hand", () => {
  it("finds the money components at all", () => {
    expect(moneyComponents.length).toBeGreaterThan(3);
  });

  it("no money component builds a money string with toFixed", () => {
    const offenders = moneyComponents
      .filter((file) => /\.toFixed\(\s*2\s*\)/.test(file.src))
      .map((file) => file.path);
    expect(offenders).toEqual([]);
  });
});
