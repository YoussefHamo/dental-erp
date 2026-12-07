import { render, screen, within } from "@testing-library/react";

import { code128Bars, code128Values } from "../features/billing/barcode";
import { PATTERNS } from "../features/billing/code128Table";
import { Receipt } from "../features/billing/components/Receipt";
import { ar } from "../i18n/ar";
import { formatEgp, fromPiasters, parseAmountInput, toPiasters } from "../features/billing/money";
import { previewTotals } from "../features/billing/pages/InvoicePage";
import { varianceLabel } from "../features/billing/pages/ShiftPage";
import type { LineDraft, Receipt as ReceiptData } from "../features/billing/types";

describe("code 128", () => {
  it("matches the published vector PJJ123C (check value 55)", () => {
    const v = code128Values("PJJ123C");
    expect(v[0]).toBe(104);
    expect(v.at(-2)).toBe(55);
    expect(v.at(-1)).toBe(106);
  });
  it("every pattern is 11 modules wide and the stop is 13", () => {
    PATTERNS.forEach((p, i) => {
      const sum = [...p].reduce((a, c) => a + Number(c), 0);
      expect(sum).toBe(i === 106 ? 13 : 11);
    });
  });
  it("draws bars inside the symbol and refuses non-ASCII", () => {
    const { bars, width } = code128Bars("INV-MI-004218");
    expect(bars.length).toBeGreaterThan(20);
    bars.forEach(([x, w]) => { expect(x).toBeGreaterThanOrEqual(10); expect(x + w).toBeLessThanOrEqual(width - 10); });
    expect(() => code128Values("فاتورة")).toThrow();
  });
});

describe("money helpers", () => {
  it("round-trips piasters without floats", () => {
    for (const v of ["0.00", "0.01", "850.00", "12345.67", "-3.50"]) expect(fromPiasters(toPiasters(v))).toBe(v);
  });
  it("parses what a cashier types and rejects the rest", () => {
    expect(parseAmountInput("2,000")).toBe("2000.00");
    expect(parseAmountInput("٢٠٠٠٫٥")).toBe("2000.50");
    for (const bad of ["", "abc", "1.234", "-5", "1e3", "1.2.3"]) expect(parseAmountInput(bad)).toBeNull();
  });
  it("formats with thousands separators and two decimals", () => {
    expect(formatEgp("1850.00")).toBe("1,850.00");
    expect(formatEgp("-1234567.5")).toBe("-1,234,567.50");
  });
});

describe("invoice preview totals", () => {
  const line = (price: string, qty: number, discount = ""): LineDraft => ({ key: 1, procedure: 1, name_ar: "x", unit_price: price, quantity: qty, tooth: "", discount, discount_reason: "" });
  it("sums lines, discounts and never goes below zero", () => {
    expect(previewTotals([line("850.00", 2, "100"), line("150.00", 1)], "50")).toEqual({ gross: 185000, discount: 15000, total: 170000 });
    expect(previewTotals([line("100.00", 1)], "500").total).toBe(0);
  });
  it("a line discount cannot exceed its line", () => {
    expect(previewTotals([line("100.00", 1, "900")], "").total).toBe(0);
  });
});

describe("shift variance label", () => {
  it("names short, over and even", () => {
    expect([varianceLabel(-1), varianceLabel(1), varianceLabel(0)]).toEqual(["shift.short", "shift.over", "shift.even"]);
  });
});

const data: ReceiptData = {
  clinic: { name_ar: "الجوهرة لطب الأسنان", name_en: "Aljawhara", branch_ar: "فرع ميامي", branch_code: "MI" },
  title: "إيصال تحصيل", number: "INV-MI-004218", barcode: "INV-MI-004218", status: "issued", printed_for: "2026-12-06T11:24:00Z",
  patient: { full_name: "نورهان سيد", file_number: "MI-000123" }, payer: null,
  lines: [{ name_ar: "حشو كومبوزيت", tooth: "26", quantity: 1, unit_price: "850.00", discount: "0.00", total: "850.00", kind: "charge", is_reversal: false }, { name_ar: "كشف", tooth: "", quantity: 2, unit_price: "150.00", discount: "0.00", total: "300.00", kind: "charge", is_reversal: false }],
  gross: "1150.00", discount: "50.00", total: "1100.00", paid: "600.00", credit: "0.00", remaining: "500.00",
  remaining_after: "500.00", drawer: null,
  payment: { kind: "payment", method: "instapay", amount: "600.00", reference: "IP-77", payer_name: "نورهان", late_collection: false, cashier: "منى عبد الله", approved_by: "", approved_at: null, voucher: false },
};

describe("receipt", () => {
  it("prints every required field with the server's numbers", () => {
    render(<Receipt data={data} />);
    const r = screen.getByTestId("receipt");
    for (const s of ["الجوهرة لطب الأسنان", "فرع ميامي", "INV-MI-004218", "MI-000123", "نورهان سيد", "حشو كومبوزيت", "850.00", "300.00", "1,150.00", "50.00", "1,100.00", "600.00", "500.00", "إنستاباي", "منى عبد الله", "IP-77"]) {
      expect(r).toHaveTextContent(s);
    }
    expect(within(r).getByTestId("barcode").querySelectorAll("rect").length).toBeGreaterThan(20);
  });
  it("prints the date and the clock as two isolated runs, so neither scrambles the other", () => {
    render(<Receipt data={data} />);
    const when = screen.getByTestId("receipt-date");
    const runs = when.querySelectorAll("bdi");
    expect(runs).toHaveLength(2);
    // The Arabic date keeps its own order, right to left...
    expect(runs[0]?.textContent).toMatch(/ديسمبر/);
    // ...and the Latin clock is its own left-to-right isolate: "1:24 PM", never "PM 1:24".
    expect(runs[1]?.getAttribute("dir")).toBe("ltr");
    expect(runs[1]?.textContent).toBe("1:24 PM");
    expect(when.textContent).toContain("6 ديسمبر 2026 · 1:24 PM");
  });
  it("does not say المدفوع twice when the payment is the whole of it", () => {
    // A first and only payment: what was taken now is the running total, so it prints once.
    const { rerender } = render(<Receipt data={{ ...data, paid: "600.00" }} />);
    expect(screen.queryByTestId("receipt-paid")).toBeNull();
    // A later payment on a part-paid invoice: the running total says something new, so it prints.
    rerender(<Receipt data={{ ...data, paid: "900.00" }} />);
    expect(screen.getByTestId("receipt-paid")).toHaveTextContent("900.00");
  });
  it("uses no colour to carry meaning: bars are black and nothing is colour-classed", () => {
    render(<Receipt data={data} />);
    const r = screen.getByTestId("receipt");
    r.querySelectorAll("rect").forEach((b) => expect(b.getAttribute("fill")).toBe("#000"));
    expect(r.querySelector("[class*=pill], [class*=success], [class*=danger]")).toBeNull();
  });
  it("prints a reversal negative with its label, and the credit as its own row", () => {
    const undone: ReceiptData = {
      ...data, total: "300.00", paid: "1150.00", credit: "850.00", remaining: "0.00",
      gross: "300.00",
      lines: [
        { name_ar: "حشو كومبوزيت", tooth: "26", quantity: 1, unit_price: "850.00", discount: "0.00", total: "850.00", kind: "charge", is_reversal: false },
        { name_ar: "كشف", tooth: "", quantity: 2, unit_price: "150.00", discount: "0.00", total: "300.00", kind: "charge", is_reversal: false },
        { name_ar: "حشو كومبوزيت", tooth: "26", quantity: 1, unit_price: "850.00", discount: "0.00", total: "850.00", kind: "reversal", is_reversal: true },
      ],
    };
    render(<Receipt data={undone} />);
    const r = screen.getByTestId("receipt");
    // The printed lines add up: 850 + 300 - 850 = الإجمالي 300.00, and المتبقي never goes negative.
    expect(r).toHaveTextContent("-850.00");
    expect(r).toHaveTextContent(ar["bill.reversal"]);
    expect(r).toHaveTextContent(ar["bill.credit"]);
    expect(r).toHaveTextContent("850.00");
    expect(r).toHaveTextContent("0.00");
  });
  it("flags a late collection and a refund", () => {
    render(<Receipt data={{ ...data, payment: { ...data.payment!, kind: "refund", late_collection: true } }} />);
    expect(screen.getByTestId("receipt")).toHaveTextContent("المسترد");
    expect(screen.getByTestId("receipt")).toHaveTextContent("تحصيل متأخر");
  });
});

describe("barcode size on the roll", () => {
  it("draws one module as 0.25 mm and stays narrower than the 72 mm print area", () => {
    render(<Receipt data={data} />);
    const svg = screen.getByTestId("barcode");
    const { width } = code128Bars(data.barcode);
    expect(svg.getAttribute("width")).toBe(`${width * 0.25}mm`);
    expect(width * 0.25).toBeLessThan(72);
    expect(svg.getAttribute("preserveAspectRatio")).toBeNull();
  });
});
