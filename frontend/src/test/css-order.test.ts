import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/** A phone rule written above the base rule it overrides loses silently: same specificity, later
 *  rule wins, and the phone keeps the desk layout. Two of those shipped and neither is visible by
 *  reading the code - a `min-width: 460px` written after the phone block that held at 360, and a
 *  one-column rule written before its own base rule that never applied (sweep, 7 Dec). This test
 *  fails if a `max-width` media block ever sits above a top-level rule with the same selector. */
type Rule = { sel: string; index: number; media: string | null; props: string[]; col0: boolean };

const parse = (css: string): Rule[] => {
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, " ");
  const out: Rule[] = [];
  const stack: { media: string | null; sel: string | null }[] = [{ media: null, sel: null }];
  let buf = "";
  for (let i = 0; i < clean.length; i += 1) {
    const ch = clean[i];
    if (ch === "{") {
      const head = buf.trim();
      const cur = stack[stack.length - 1]!;
      if (head.startsWith("@media")) {
        stack.push({ media: head, sel: null });
      } else {
        stack.push({ media: cur.media, sel: head });
        // A rule inside a block is indented; one written at column 0 inside a block landed there
        // by accident - it was pasted into the wrong place and only that block ever sees it.
        const lastLine = buf.slice(buf.lastIndexOf("\n") + 1);
        out.push({ sel: head, index: i, media: cur.media, props: [], col0: !/^\s/.test(lastLine) });
      }
      buf = "";
    } else if (ch === "}") {
      if (stack.length > 1) stack.pop();
      buf = "";
    } else if (ch === ";") {
      const decl = buf.trim();
      const prop = decl.split(":")[0]?.trim();
      const owner = [...stack].reverse().find((frame) => frame.sel !== null);
      const rule = owner ? out.filter((r) => r.sel === owner.sel).pop() : undefined;
      if (prop && rule && !rule.props.includes(prop)) rule.props.push(prop);
      buf = "";
    } else {
      buf += ch;
    }
  }
  return out;
};

const files = ["src/styles/components.css", "src/styles/invoice.css", "src/styles/reports.css", "src/styles/statement.css"];

describe("a phone rule comes after the rule it overrides", () => {
  for (const file of files) {
    it(file, () => {
      const rules = parse(readFileSync(resolve(process.cwd(), file), "utf8"));
      const offenders: string[] = [];
      for (const rule of rules) {
        if (!rule.media || !/max-width/.test(rule.media)) continue;
        const later = rules.find(
          (other) =>
            other.media === null &&
            other.sel === rule.sel &&
            other.index > rule.index &&
            other.props.some((prop) => rule.props.includes(prop)),
        );
        if (later) offenders.push(`${rule.sel} (phone rule at ${rule.index}, base rule at ${later.index})`);
      }
      expect(offenders).toEqual([]);
    });
  }
});

describe("a rule inside a block is indented, so it did not land there by accident", () => {
  for (const file of files) {
    it(file, () => {
      const rules = parse(readFileSync(resolve(process.cwd(), file), "utf8"));
      const strays = rules.filter((rule) => rule.media !== null && rule.col0);
      expect(strays.map((rule) => `${rule.media} > ${rule.sel}`)).toEqual([]);
    });
  }
});
