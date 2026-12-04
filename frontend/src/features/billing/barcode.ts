import { PATTERNS } from "./code128Table";

const START_B = 104;
const STOP = 106;

/** Code 128 set B: printable ASCII 32-126. The check digit is the weighted sum mod 103. */
export function code128Values(text: string): number[] {
  const codes = [...text].map((ch) => {
    const n = ch.charCodeAt(0);
    if (n < 32 || n > 126) throw new Error(`Code 128-B cannot encode ${JSON.stringify(ch)}`);
    return n - 32;
  });
  const sum = codes.reduce((acc, v, i) => acc + v * (i + 1), START_B);
  return [START_B, ...codes, sum % 103, STOP];
}

/** Bars as [x, width] in module units, plus the total width (includes the 10 module quiet zones). */
export function code128Bars(text: string): { bars: [number, number][]; width: number } {
  const bars: [number, number][] = [];
  let x = 10;
  for (const v of code128Values(text)) {
    let bar = true;
    for (const ch of PATTERNS[v] ?? "") {
      const w = Number(ch);
      if (bar) bars.push([x, w]);
      x += w;
      bar = !bar;
    }
  }
  return { bars, width: x + 10 };
}
