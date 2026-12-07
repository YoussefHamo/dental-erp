import { readFileSync } from "node:fs";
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
    const body = rules(phone).find((r) => r.sel.includes(".lines.money-table tbody td"))?.body ?? "";
    expect(body).toMatch(/overflow-wrap:\s*break-word/);
    expect(body).not.toMatch(/overflow-wrap:\s*anywhere/);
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
