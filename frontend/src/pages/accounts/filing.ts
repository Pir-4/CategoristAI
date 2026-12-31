// What a row of the history offers: a Category, a split, or neither. What is
// left to file is the backend's rule (`useLeftToFile`), not one of these.

import type { Schemas } from "../../api";

type Transaction = Schemas["TransactionResponse"];

/**
 * Money that crosses the edge of the User's Accounts (GLOSSARY: Category). The
 * backend's `CATEGORISABLE_TYPES` decides, and refuses the rest: this only
 * keeps a picker from offering what would be refused, and follows a change there.
 */
const FILED: Record<Schemas["TransactionType"], boolean> = {
  expense: true,
  income: true,
  refund: true,
  external_transfer: true,
  internal_transfer: false,
  interest: false,
  opening_balance: false,
};

/** Whether it can carry a Category. A transfer in a Reimbursement cannot: its purchases do. */
export function canBeFiled(transaction: Transaction): boolean {
  return FILED[transaction.transaction_type] && transaction.reimbursement_id === null;
}

/** Whether it can be split into purchases: money that did go to someone else. */
export function canBeSplit(transaction: Transaction): boolean {
  return (
    transaction.transaction_type === "external_transfer" &&
    transaction.amount.startsWith("-") &&
    transaction.bank_state !== "reverted"
  );
}

/**
 * Whether its row offers to say that it covers several months (GLOSSARY: Spread
 * Payment). It needs a Category for that, and the row says so when asked. One
 * already marked can be changed whatever became of it.
 */
export function canBeSpread(transaction: Transaction): boolean {
  return (
    transaction.spread !== null ||
    (canBeFiled(transaction) && transaction.bank_state !== "reverted")
  );
}

/**
 * Whether its row may ask for a Category while it has none. One that can be
 * filed but need not be must not look as if it missed something: one made
 * before its Account is filed from, or whose money never moved.
 */
export function asksForCategory(transaction: Transaction, filingStart: string | null): boolean {
  const isBeforeFiling = filingStart !== null && transaction.start_date < filingStart;
  return !isBeforeFiling && transaction.bank_state !== "reverted";
}
