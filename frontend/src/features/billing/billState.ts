import type { MessageKey } from "../../i18n";
import { toPiasters } from "./money";

/**
 * What a bill's chip may say, read from what is still owed.
 *
 * The status field alone is not enough: an invoice whose charges were reversed down to zero still
 * carries `paid_state: "unpaid"`, so the chip said "غير مدفوعة" next to "المتبقي 0.00" and
 * "الفاتورة متسددة بالكامل" on the same screen (Main, 7 Dec). One function, so the invoice page,
 * the list and the patient's money tab cannot drift from each other.
 */
export function billStateKey(bill: { status: string; paid: string; remaining: string; paid_state?: string }): MessageKey {
  if (bill.status === "draft") return "bill.status.draft";
  if (bill.status === "void") return "bill.status.void";
  if (toPiasters(bill.remaining) <= 0) {
    // Nothing is owed. Either it was paid, or the charges were reversed away; both are settled,
    // and only the first was paid, so the chip must not say money came in when none did.
    return toPiasters(bill.paid) > 0 ? "bill.state.paid" : "bill.state.settled";
  }
  return bill.paid_state === "partial" || toPiasters(bill.paid) > 0 ? "bill.state.partial" : "bill.state.unpaid";
}
