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

/**
 * 2026 in pounds on 20 May, filed from 1 March: Groceries, in no group, bought
 * for 12.00 in April, nothing earned or put aside, and nothing left to file.
 */
export const STATISTICS: Schemas["StatisticsResponse"] = (() => {
  const line = (april: string) => ({
    figures: [null, null, "0.00", april, "0.00", null, null, null, null, null, null, null],
    total: april,
  });
  return {
    period: {
      scale: "year",
      first: "2026-01-01",
      last: "2026-12-31",
      previous: null,
      next: null,
    },
    columns: line("0.00").figures.map((figure, index) => {
      const day = (date: number) => new Date(date).toISOString().slice(0, 10);
      return {
        first: day(Date.UTC(2026, index, 1)),
        last: day(Date.UTC(2026, index + 1, 0)),
        has_data: figure !== null,
      };
    }),
    currency: "GBP",
    currencies: ["GBP"],
    anything_filed: true,
    spending: {
      ...line("12.00"),
      groups: [
        {
          ...line("12.00"),
          group_id: null,
          name: null,
          categories: [{ ...line("12.00"), category_id: "c1", name: "Groceries" }],
        },
      ],
    },
    income: { ...line("0.00"), groups: [] },
    interest: line("0.00"),
    savings: { ...line("0.00"), groups: [] },
    not_filed: { money_in: line("0.00"), money_out: line("0.00") },
    what_is_left: {
      net_income: "-12.00",
      savings_rate: null,
      from_earlier_money: null,
      provisional: false,
    },
    data_through: { day: "2026-05-14", behind: [] },
  };
})();

/** May 2026 through the 14th beside April, of the same User: Groceries for 5.00 where it was 12.00. */
export const COMPARISON: Schemas["ComparisonResponse"] = {
  month: { first: "2026-05-01", last: "2026-05-31" },
  currency: "GBP",
  compared_to: "previous_month",
  waits_for_data: false,
  compared_with: [{ first: "2026-04-01", last: "2026-04-30" }],
  through: "2026-05-14",
  full_months: [
    { first: "2026-03-01", last: "2026-03-31" },
    { first: "2026-04-01", last: "2026-04-30" },
  ],
  left_out: [],
  spending: { amount: "5.00", usual: "12.00", difference: "-7.00" },
  pace: Array.from({ length: 14 }, (_, index) => ({
    day: `2026-05-${String(index + 1).padStart(2, "0")}`,
    spent: "5.00",
    usual: "12.00",
  })),
  changes: [
    {
      category_id: "c1",
      name: "Groceries",
      kind: "spending",
      amount: "5.00",
      usual: "12.00",
      difference: "-7.00",
    },
  ],
};
