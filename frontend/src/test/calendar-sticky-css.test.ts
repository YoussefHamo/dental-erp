import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/** The day's time column pins to the inline start while the grid scrolls sideways. It only pins
 *  if three things hold at once: there is one scroller, the head and body are as wide as their
 *  columns, and the layout is flex with the gutter fixed and the columns growing. Each of those
 *  was broken in turn, so each gets a rule here. Proven by measurement in the browser; this test
 *  is the guard against a later edit quietly bringing a second scroller back. */
describe("day calendar sticky gutter css", () => {
  const css = readFileSync(resolve(process.cwd(), "src/styles/booking.css"), "utf8");
  const tsx = readFileSync(
    resolve(process.cwd(), "src/features/appointments/components/DayCalendar.tsx"),
    "utf8",
  );

  function rulesFor(name: string): string[] {
    return [...css.matchAll(/([^{}]*)\{([^{}]*)\}/g)]
      .filter(([, sel]) => new RegExp(`\\.${name}(?![\\w-])`).test(sel ?? ""))
      .map(([, , body]) => body ?? "");
  }

  it("the body is not a scroller of its own", () => {
    expect(css.length, "css loaded").toBeGreaterThan(1000);
    const bodies = rulesFor("cal__body");
    expect(bodies.length).toBeGreaterThan(0);
    for (const body of bodies) {
      const scroll = /(^|[;\s])overflow(-y|-x)?\s*:\s*(auto|scroll|hidden)/.exec(body);
      expect(scroll?.[0] ?? "", `cal__body must not scroll: ${body}`).toBe("");
    }
  });

  it("the calendar mounts the body without the scroll-area class", () => {
    expect(tsx).toMatch(/className="cal__body"/);
    expect(tsx).not.toMatch(/cal__body scroll-area/);
  });

  it("the head and body are as wide as their columns, so sticky has a block to sit in", () => {
    for (const name of ["cal__head", "cal__body"]) {
      const joined = rulesFor(name).join("\n");
      expect(joined, name).toMatch(/width:\s*max-content/);
      expect(joined, name).toMatch(/min-width:\s*100%/);
    }
    const head = rulesFor("cal__head").join("\n");
    expect(head).toMatch(/position:\s*sticky/);
    expect(head).toMatch(/top:\s*0/);
  });

  it("the gutter is fixed and the columns grow", () => {
    for (const name of ["cal__gutter", "cal__head-gutter"]) {
      expect(rulesFor(name).join("\n"), name).toMatch(/flex:\s*0 0 var\(--gutter\)/);
    }
    for (const name of ["cal__col", "doc-head"]) {
      expect(rulesFor(name).join("\n"), name).toMatch(/flex:\s*1 0 var\(--col-min/);
    }
  });
});
