import { ApiError } from "../../lib/http";
import { t, type MessageKey } from "../../i18n";

const KNOWN: Record<string, MessageKey> = {
  no_open_shift: "bill.err.no_open_shift",
  overpayment: "bill.err.overpayment",
  invoice_settled: "bill.err.invoice_settled",
  no_price: "bill.err.no_price",
  no_grade: "bill.err.no_grade",
  no_company_price: "bill.err.no_company_price",
  company_inactive: "bill.err.company_inactive",
  company_contract_ended: "bill.err.company_contract_ended",
  discount_not_allowed: "bill.err.discount_not_allowed",
  discount_above_limit: "bill.err.discount_above_limit",
  discount_too_big: "bill.err.discount_too_big",
  shift_closed: "bill.err.shift_closed",
  invoice_not_draft: "bill.err.invoice_not_draft",
  plan_sum_mismatch: "bill.err.plan_sum_mismatch",
  past_due_date: "bill.err.past_due_date",
  invoice_has_payments: "bill.err.invoice_has_payments",
  refund_too_big: "bill.err.refund_too_big",
  invoice_not_payable: "bill.err.invoice_not_payable",
  invoice_is_draft: "bill.err.invoice_is_draft",
  empty_invoice: "bill.err.empty_invoice",
  nothing_due: "bill.err.nothing_due",
  permission_denied: "bill.err.forbidden",
  shift_has_drafts: "shift.err.shift_has_drafts",
  shift_unpaid_patients: "shift.err.unpaid_patients",
  shift_open: "shift.err.shift_open",
  shift_already_reviewed: "shift.err.shift_already_reviewed",
  review_note_required: "shift.err.review_note_required",
  type_not_priced: "bill.err.type_not_priced",
  entry_not_completed: "bill.err.entry_not_completed",
  entry_already_invoiced: "bill.err.entry_already_invoiced",
  entry_nothing_to_pay: "bill.err.entry_nothing_to_pay",
  entry_not_priced: "bill.err.entry_not_priced",
  entry_invoiced: "bill.err.entry_invoiced",
  company_has_prices: "bill.err.company_has_prices",
  percent_company_has_no_price_list: "bill.err.percent_company_has_no_price_list",
  no_entries: "bill.err.no_entries",
  shift_already_open: "shift.err.shift_already_open",
  shift_other_cashier: "shift.err.shift_other_cashier",
};

/** A refused money action says why, in words the cashier can act on. */
export function billError(e: unknown): string {
  if (e instanceof ApiError) {
    const key = KNOWN[e.code];
    if (key) return t(key);
    if (e.status === 400) return t("bill.err.invalid");
  }
  return t("bill.err.generic");
}
