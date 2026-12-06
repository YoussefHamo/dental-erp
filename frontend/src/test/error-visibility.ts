import { expect } from "vitest";

/** Where a failure message has to be for a person to read it (Youssef, 6 Dec).
 *
 * jsdom has no layout, so this asserts the structure that made the message invisible in the real
 * app: inside a dialog the message belongs in the foot beside the buttons, and on a page it must
 * not sit inside a box that scrolls on its own (the table wrapper) where it can be scrolled past.
 * The pixel half - is it inside the window at 1280x720 and 390 wide - is the browser probe's job,
 * and every screen that gets a fix is driven there before it is called done.
 */
export function expectErrorBesideAction(el: HTMLElement) {
  const dialog = el.closest('[role="dialog"]');
  if (dialog) {
    expect(el.closest(".dlg__foot"), "a dialog's failure belongs in its foot, above the action bar").not.toBeNull();
    expect(el.closest(".dlg__body"), "and not in the body, which scrolls").toBeNull();
    return;
  }
  expect(el.closest(".lines-scroll"), "a page failure must not live inside the scrolling table").toBeNull();
}
