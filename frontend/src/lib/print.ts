/** One surface prints at a time, on its own paper.
 *
 * Two print surfaces live in this app: the A4 clinic sheet (prescription, consent) and the
 * 80 mm invoice receipt. A stylesheet cannot say "only when my surface is on screen", and the
 * last `@page` rule wins, so a static rule in one stylesheet silently resizes the other's paper.
 * Instead exactly one `@page` rule exists while a print is in flight, the one for the surface
 * being printed, and it is removed when the print is over.
 */

export interface Paper {
  size: string;
  margin: string;
}

export const A4_SHEET: Paper = { size: "A4", margin: "12mm" };
export const RECEIPT_ROLL: Paper = { size: "80mm 297mm", margin: "0" };

const STYLE_ID = "print-paper";

export function printSurface(paper: Paper): void {
  document.getElementById(STYLE_ID)?.remove();
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = `@page { size: ${paper.size}; margin: ${paper.margin}; }`;
  document.head.appendChild(style);

  // A rule left behind is harmless: the next print replaces it before the dialog opens.
  // A timer that removed it mid-dialog would re-render the preview on default paper.
  window.addEventListener("afterprint", () => style.remove(), { once: true });
  window.print();
}
