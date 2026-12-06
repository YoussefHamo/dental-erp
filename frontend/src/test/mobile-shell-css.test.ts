import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/** A phone at 390 is a screen too.
 *
 *  The shell drew a 216px rail beside the page, which left 174px for everything else: the day view
 *  was clipped with no way to scroll it and the waitlist sat off the screen. The rail is a drawer
 *  under 900px and the day is one column. The desk layout is the rule that must not move, so both
 *  files are checked twice: the phone block at the end, and the desktop rule it sits beside.
 */
const read = (file: string) => readFileSync(resolve(process.cwd(), file), "utf8");
const phoneBlock = (css: string) => {
  const at = css.indexOf("@media (max-width: 900px)");
  expect(at, "no max-width: 900px block").toBeGreaterThan(-1);
  return css.slice(at);
};

describe("the shell at phone widths", () => {
  const css = read("src/styles/shell.css");
  const phone = phoneBlock(css);
  const desk = css.slice(0, css.indexOf("@media (max-width: 900px)"));

  it("keeps the rail as a column on a desk", () => {
    expect(desk).toMatch(/\.app\s*\{[^}]*grid-template-columns:\s*var\(--rail-width\)/);
  });

  it("gives the page the whole width on a phone", () => {
    expect(phone).toMatch(/\.app\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
    expect(phone).toMatch(/\.app__main\s*\{[^}]*grid-column:\s*1/);
  });

  it("turns the rail into a drawer that is out of the way until it is opened", () => {
    expect(phone).toMatch(/\.rail\s*\{[^}]*position:\s*fixed/);
    expect(phone).toMatch(/\.rail\s*\{[^}]*visibility:\s*hidden/);
    expect(phone).toMatch(/\.rail\.is-open\s*\{[^}]*visibility:\s*visible/);
    // hidden, not merely moved: a link you cannot see must not be reachable by Tab either
    expect(phone).toMatch(/\.rail-scrim\s*\{[^}]*position:\s*fixed/);
  });

  it("gives the phone a magnifier instead of a field too narrow to hold its own placeholder", () => {
    // "ابحث باسم المر" at 390 and "ابـ" at 320 read as a broken screen, not a small one.
    expect(desk).toMatch(/\.topbar__search-btn,\s*\n?\.topbar__search-close\s*\{\s*display:\s*none/);
    expect(phone).toMatch(/\.topbar__search\s*\{\s*display:\s*none/);
    expect(phone).toMatch(/\.topbar\.is-searching \.topbar__search\s*\{[^}]*display:\s*flex/);
    expect(phone).toMatch(/\.topbar\.is-searching \.topbar__search-close\s*\{[^}]*display:\s*inline-flex/);
  });

  it("has no menu button on a desk, where the rail is already there", () => {
    expect(desk).toMatch(/\.topbar__menu\s*\{\s*display:\s*none/);
    expect(phone).toMatch(/\.topbar__menu\s*\{\s*display:\s*inline-flex/);
  });

  it("scrolls the page at every width instead of clipping what does not fit", () => {
    // The page used to be clipped on a desk, so a screen taller than the window (the patients
    // list, the reports, a long form) lost its bottom with no wheel and no scrollbar. It is the
    // vertical scroller now, at 1280 as well as at 390.
    expect(desk).toMatch(/\.page\s*\{[^}]*overflow-y:\s*auto/);
    expect(desk).toMatch(/\.page\s*\{[^}]*overflow-x:\s*hidden/);
    expect(phone).toMatch(/\.page\s*\{[^}]*overflow-y:\s*auto/);
    expect(phone).toMatch(/\.page\s*\{[^}]*overflow-x:\s*hidden/);
  });

  it("keeps the day view a fixed frame on a desk, and hands it to the page on a phone", () => {
    // The calendar and the day list have their own scrollers: a second one around them makes the
    // two fight under the wheel. The phone block comes later in the file, so its .page rule wins
    // there and the day view scrolls with the page like every other screen.
    expect(css).toMatch(/\.page--scroll\s*\{\s*overflow:\s*hidden\s*;?\s*\}/);
    expect(css.indexOf(".page--scroll { overflow: hidden }")).toBeLessThan(
      css.indexOf("@media (max-width: 900px)"),
    );
    expect(phone).toMatch(/\.page\s*\{[^}]*overflow-y:\s*auto/);
  });
});

describe("a table wider than the phone", () => {
  const css = read("src/styles/components.css");
  const phone = phoneBlock(css);
  const desk = css.slice(0, css.indexOf("@media (max-width: 900px)"));

  it("is not wrapped on a desk: the table stays the card's own child", () => {
    expect(desk).toMatch(/\.lines-scroll\s*\{\s*display:\s*contents/);
  });

  it("scrolls sideways inside its own box on a phone", () => {
    expect(phone).toMatch(/\.lines-scroll\s*\{[^}]*display:\s*block/);
    expect(phone).toMatch(/\.lines-scroll\s*\{[^}]*overflow-x:\s*auto/);
  });

  it("lets a card head take as many lines as it needs", () => {
    expect(phone).toMatch(/\.card__head\s*\{[^}]*flex-wrap:\s*wrap/);
    expect(phone).toMatch(/\.chart__chips\s*\{\s*flex-wrap:\s*wrap/);
  });
});

describe("the day view at phone widths", () => {
  const css = read("src/styles/booking.css");
  const phone = phoneBlock(css);
  const desk = css.slice(0, css.indexOf("@media (max-width: 900px)"));

  it("keeps the desk's calendar and its 292px waitlist column", () => {
    expect(desk).toMatch(/\.booking\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)\s*292px/);
  });

  it("stacks the day in one column on a phone", () => {
    expect(phone).toMatch(/\.page--scroll \.booking\s*\{[^}]*display:\s*flex/);
    expect(phone).toMatch(/\.page--scroll \.booking\s*\{[^}]*flex-direction:\s*column/);
  });

  it("lets the calendar and the list grow, and the page carry them", () => {
    // A window inside the page is the second scroller that makes iOS jump between the two.
    expect(phone).toMatch(/\.page--scroll \.cal\s*\{[^}]*height:\s*auto/);
    expect(phone).toMatch(/\.page--scroll \.daylist\s*\{[^}]*height:\s*auto/);
    expect(phone).toMatch(/\.page--scroll \.daylist\s*\{[^}]*overflow-y:\s*visible/);
  });

  it("keeps the calendar sideways only, so the page is the one vertical scroller", () => {
    expect(phone).toMatch(/\.page--scroll \.cal__scroll\s*\{[^}]*overflow-x:\s*auto/);
    expect(phone).toMatch(/\.page--scroll \.cal__scroll\s*\{[^}]*overflow-y:\s*clip/);
  });

  it("does not leave the waitlist as a fixed column", () => {
    expect(phone).toMatch(/\.page--scroll \.waitlist\s*\{[^}]*flex:\s*0 0 auto/);
  });
});
