// One of each thing the screens show, for a test to vary: `{ ...ACCOUNT, name:
// "Joint" }`. A test says what matters to it, and a field added to the API is
// added here. What a test relies on it states itself, even when it is the same.

import type { Schemas } from "../api/client";

export const ACCOUNT: Schemas["AccountResponse"] = {
  id: "a1",
  name: "Everyday",
  institution: "revolut",
  product: "Current",
  currency: "GBP",
  aliases: [],
  is_active: true,
  filing_start: null,
  draft_batch_id: null,
};

/** A purchase left to file on `ACCOUNT`, made on Sunday evening and booked two days later, in another month. */
export const TRANSACTION: Schemas["TransactionResponse"] = {
  id: "t1",
  account_id: "a1",
  batch_id: "b1",
  start_date: "2026-11-29T18:05:00",
  completed_date: "2026-12-01T06:10:00",
  amount: "-12.00",
  fee: "0.00",
  merchant: "Example Shop",
  category_id: null,
  reimbursement_id: null,
  bank_state: "settled",
  status: "uncategorized",
  reported_balance: null,
  transaction_type: "expense",
  note: null,
  spread: null,
  created_at: "2026-12-02T10:00:00Z",
};

export const GROCERIES: Schemas["CategoryResponse"] = {
  id: "c1",
  name: "Groceries",
  description: null,
  group_id: null,
  kind: "spending",
  is_active: true,
  created_at: "2026-12-30T10:00:00Z",
};
