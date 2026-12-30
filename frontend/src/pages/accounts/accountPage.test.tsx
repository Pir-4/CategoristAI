// @vitest-environment jsdom

import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";

const ACCOUNT: Schemas["AccountResponse"] = {
  id: "a1",
  name: "Everyday",
  institution: "revolut",
  product: "Current",
  currency: "GBP",
  aliases: [],
  is_active: true,
  draft_batch_id: null,
};

/** Made on Sunday evening and booked two days later, in another month. */
const PURCHASE: Schemas["TransactionResponse"] = {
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
  created_at: "2026-12-02T10:00:00Z",
};

/** The Account page over this history, with whatever else a test answers. */
function openAccount(history: () => Schemas["TransactionResponse"][], routes: Routes = {}) {
  return startApp("/accounts/a1", {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/balances": () => [],
    "GET /accounts/{account_id}/transactions": history,
    "GET /institutions": () => [],
    ...routes,
  });
}

/** The row of the table that names this merchant. */
async function rowOf(merchant: string) {
  return screen.findByRole("row", { name: new RegExp(merchant) });
}

it("shows when each payment was made, and no time where the bank gave none", async () => {
  // Given a purchase booked two days after it was made, and one the bank
  // gave no time for.
  await openAccount(() => [
    PURCHASE,
    { ...PURCHASE, id: "t2", merchant: "Example Vault", start_date: "2026-11-28T00:00:00" },
  ]);

  // Then the first shows its Purchase Day with the time, not the day of booking.
  const timed = (await rowOf("Example Shop")).textContent;
  expect(timed).toContain("Sun, 29 Nov 2026, 18:05");
  expect(timed).not.toContain("Dec");

  // And the second its day alone.
  const untimed = (await rowOf("Example Vault")).textContent;
  expect(untimed).toContain("Sat, 28 Nov 2026");
  expect(untimed).not.toContain("00:00");
});

it("shows a Note in its row and clears it when it is emptied", async () => {
  // Given a Transaction with a Note.
  let stored: Schemas["TransactionResponse"] = { ...PURCHASE, note: "Lunch in town" };
  const { user, backend } = await openAccount(() => [stored], {
    "PATCH /transactions/{transaction_id}": ({ body }) => {
      stored = { ...stored, note: body.note ?? null };
      return stored;
    },
  });

  // Then its row says it without a click.
  const row = within(await rowOf("Example Shop"));
  expect(row.getByText("Lunch in town")).toBeDefined();

  // When the User empties it and saves.
  await user.click(row.getByRole("button", { name: "Edit note" }));
  await user.clear(row.getByRole("textbox", { name: "Note" }));
  await user.click(row.getByRole("button", { name: "Save" }));

  // Then the row has no Note and offers to add one, with the focus there.
  const add = await row.findByRole("button", { name: "Add a note" });
  expect(row.queryByText("Lunch in town")).toBeNull();
  expect(document.activeElement).toBe(add);

  // And that is what was sent, once, for that Transaction.
  const [saved, ...others] = backend.sent("PATCH /transactions/{transaction_id}");
  expect(others).toEqual([]);
  expect(saved).toMatchObject({ path: { transaction_id: "t1" }, body: { note: null } });
});

it("keeps what was written when the Note is refused, and says why", async () => {
  // Given a backend that refuses the Note.
  const { user } = await openAccount(() => [PURCHASE], {
    "PATCH /transactions/{transaction_id}": () => refusal(404, "transaction_not_found"),
  });

  // When the User writes one and presses Enter.
  const row = within(await rowOf("Example Shop"));
  await user.click(row.getByRole("button", { name: "Add a note" }));
  await user.keyboard("Lunch in town{Enter}");

  // Then the reason is beside the field, and the words are still in it.
  const field = row.getByRole<HTMLTextAreaElement>("textbox", { name: "Note" });
  expect(await row.findByText("transaction_not_found")).toBeDefined();
  expect(field.value).toBe("Lunch in town");
});
