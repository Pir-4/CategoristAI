// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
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
  filing_start: null,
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

const GROCERIES: Schemas["CategoryResponse"] = {
  id: "c1",
  name: "Groceries",
  description: null,
  group_id: null,
  is_active: true,
  created_at: "2026-12-30T10:00:00Z",
};
const TRAVEL = { ...GROCERIES, id: "c2", name: "Travel" };

/** The Account page over this history, with whatever else a test answers. */
function openAccount(history: () => Schemas["TransactionResponse"][], routes: Routes = {}) {
  return startApp("/accounts/a1", {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [],
    "GET /accounts/{account_id}/transactions": history,
    "GET /institutions": () => [],
    "GET /categories": () => [GROCERIES, TRAVEL],
    "GET /category-groups": () => [],
    ...routes,
  });
}

/** Where the Category of a row is chosen. */
function pickerOf(merchant: string) {
  return screen.findByRole<HTMLInputElement>("combobox", { name: `Category of ${merchant}` });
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

it("files a Transaction with the keyboard and goes on to the next that can be filed", async () => {
  // Given two purchases with a transfer between the User's own Accounts in between.
  const { user, backend } = await openAccount(
    () => [
      PURCHASE,
      { ...PURCHASE, id: "t2", merchant: "To Savings", transaction_type: "internal_transfer" },
      { ...PURCHASE, id: "t3", merchant: "Example Cafe" },
    ],
    {
      "PATCH /transactions/{transaction_id}": ({ body }) => ({
        ...PURCHASE,
        category_id: body.category_id ?? null,
      }),
    },
  );
  const shop = await pickerOf("Example Shop");
  await waitFor(() => expect(shop.disabled).toBe(false));

  // When the User searches in the first and presses Enter.
  await user.click(shop);
  await user.keyboard("trav{Enter}");

  // Then the focus is on the second purchase: the transfer has nothing to choose.
  expect(document.activeElement).toBe(await pickerOf("Example Cafe"));
  expect(screen.queryByRole("combobox", { name: "Category of To Savings" })).toBeNull();

  // And the choice was sent, and is still there once it is answered.
  await waitFor(() =>
    expect(backend.sent("PATCH /transactions/{transaction_id}")).toMatchObject([
      { path: { transaction_id: "t1" }, body: { category_id: "c2" } },
    ]),
  );
  expect(shop.value).toBe("Travel");
});

it("puts a refused Category back to what is stored, and says why", async () => {
  // Given a filed Transaction, and a Category archived elsewhere meanwhile.
  const { user } = await openAccount(() => [{ ...PURCHASE, category_id: "c1" }], {
    "PATCH /transactions/{transaction_id}": () => refusal(422, "category_archived"),
  });
  const picker = await pickerOf("Example Shop");
  await waitFor(() => expect(picker.value).toBe("Groceries"));

  // When the User chooses it.
  await user.click(picker);
  await user.click(await screen.findByRole("option", { name: "Travel" }));

  // Then the reason names the Transaction, and the row shows what is stored.
  const notice = await screen.findByRole("alert");
  expect(notice.textContent).toContain("Example Shop");
  expect(notice.textContent).toContain("category_archived");
  expect(picker.value).toBe("Groceries");
});

it("creates a missing Category from the picker and files the Transaction there", async () => {
  // Given a User about to file a kind of spending for the first time.
  let categories = [GROCERIES, TRAVEL];
  let stored = PURCHASE;
  const { user, backend } = await openAccount(
    () => [stored, { ...PURCHASE, id: "t2", merchant: "Example Cafe" }],
    {
      "GET /categories": () => categories,
      "POST /categories": ({ body }) => {
        const created = { ...GROCERIES, id: "c3", name: body.name };
        categories = [...categories, created];
        return created;
      },
      "PATCH /transactions/{transaction_id}": ({ body }) => {
        stored = { ...stored, category_id: body.category_id ?? null };
        return stored;
      },
    },
  );
  const picker = await pickerOf("Example Shop");
  await waitFor(() => expect(picker.disabled).toBe(false));

  // When they type its name: Enter alone must not make one of a misspelt name.
  await user.click(picker);
  await user.keyboard("Lunch{Enter}");
  expect(backend.sent("POST /categories")).toEqual([]);
  await user.keyboard("{ArrowDown}{Enter}");

  // Then it is made and chosen in that row, and the focus is on the next.
  await waitFor(() =>
    expect(backend.sent("PATCH /transactions/{transaction_id}")).toMatchObject([
      { path: { transaction_id: "t1" }, body: { category_id: "c3" } },
    ]),
  );
  expect(backend.sent("POST /categories").map((each) => each.body)).toEqual([{ name: "Lunch" }]);
  expect(picker.value).toBe("Lunch");
  expect(document.activeElement).toBe(await pickerOf("Example Cafe"));
});

it("shows an archived Category in its row and does not offer it", async () => {
  // Given a Transaction filed under a Category that was archived later.
  const { user } = await openAccount(() => [{ ...PURCHASE, category_id: "c2" }], {
    "GET /categories": () => [GROCERIES, { ...TRAVEL, is_active: false }],
  });

  // Then its row still says so.
  const picker = await pickerOf("Example Shop");
  await waitFor(() => expect(picker.value).toBe("Travel"));

  // And only the other one can be chosen, or none.
  await user.click(picker);
  const options = await screen.findAllByRole("option");
  expect(options.map((each) => each.textContent)).toEqual(["No category", "Groceries"]);
});

it("offers Categories under their groups and still finds one by its name", async () => {
  // Given a Category in none, one in a group, and a group nothing can be chosen from.
  const { user, backend } = await openAccount(() => [PURCHASE], {
    "GET /categories": () => [GROCERIES, { ...TRAVEL, group_id: "g2" }],
    "GET /category-groups": () => [
      { id: "g1", name: "Essential" },
      { id: "g2", name: "Leisure" },
    ],
    "PATCH /transactions/{transaction_id}": () => ({ ...PURCHASE, category_id: "c1" }),
  });
  const picker = await pickerOf("Example Shop");
  await waitFor(() => expect(picker.disabled).toBe(false));

  // Then the headings are in the order of the Categories page, the empty one left out.
  await user.click(picker);
  const headings = await screen.findAllByRole("group");
  expect(headings.map((each) => each.textContent)).toEqual([
    "LeisureTravel",
    "Without a groupGroceries",
  ]);

  // And a search takes the first Category found, not a heading.
  await user.keyboard("gro{Enter}");
  await waitFor(() =>
    expect(backend.sent("PATCH /transactions/{transaction_id}")).toMatchObject([
      { body: { category_id: "c1" } },
    ]),
  );
});

it("leads from the last row of a page to the first of the next one by keyboard", async () => {
  // Given one Transaction more than a page holds.
  const last = { ...PURCHASE, id: "t25", merchant: "Last of the page" };
  const { user } = await openAccount(
    () => [
      ...Array.from({ length: 24 }, (_, index) => ({ ...PURCHASE, id: `t${index + 1}` })),
      last,
      { ...PURCHASE, id: "t26", merchant: "First of the next" },
    ],
    { "PATCH /transactions/{transaction_id}": () => ({ ...last, category_id: "c2" }) },
  );
  const picker = await pickerOf("Last of the page");
  await waitFor(() => expect(picker.disabled).toBe(false));

  // When the User files the last row, and presses Enter on what comes next.
  await user.click(picker);
  await user.keyboard("trav{Enter}");
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Next page" }));
  await user.keyboard("{Enter}");

  // Then they go on from the first row of the new page.
  expect(document.activeElement).toBe(await pickerOf("First of the next"));
});

it("leaves the focus where the User went while a Note was being saved", async () => {
  // Given a backend that takes its time.
  let answer = () => {};
  const { user } = await openAccount(() => [PURCHASE], {
    "PATCH /transactions/{transaction_id}": async ({ body }) => {
      await new Promise<void>((resolve) => {
        answer = resolve;
      });
      return { ...PURCHASE, note: body.note ?? null };
    },
  });
  const row = within(await rowOf("Example Shop"));
  await user.click(row.getByRole("button", { name: "Add a note" }));
  await user.keyboard("Lunch in town{Enter}");

  // When they go on to the Category before it answers.
  const picker = await pickerOf("Example Shop");
  await user.click(picker);
  answer();

  // Then the Note is there, and they are still at the Category.
  expect(await row.findByRole("button", { name: "Edit note" })).toBeDefined();
  expect(document.activeElement).toBe(picker);
});

it("asks for no Category before the Filing Start, and still lets one be chosen", async () => {
  // Given a purchase made the day before the Account's Filing Start and
  // booked after it, and one made on the day itself.
  await openAccount(
    () => [
      { ...PURCHASE, id: "t2", merchant: "Example Cafe", start_date: "2026-11-30T00:00:00" },
      PURCHASE,
    ],
    { "GET /accounts": () => [{ ...ACCOUNT, filing_start: "2026-11-30" }] },
  );

  // Then only the later one invites a choice, and both can take one.
  const later = await pickerOf("Example Cafe");
  const earlier = await pickerOf("Example Shop");
  await waitFor(() => expect(later.placeholder).toBe("Choose a category"));
  expect(earlier.placeholder).not.toBe("Choose a category");
  expect(earlier.disabled).toBe(false);
});

it("asks for no Category for a payment that never went through", async () => {
  // Given a purchase the bank took back, and one it did not.
  await openAccount(() => [
    { ...PURCHASE, id: "t2", merchant: "Example Cafe", bank_state: "reverted" },
    PURCHASE,
  ]);

  const kept = await pickerOf("Example Shop");
  await waitFor(() => expect(kept.placeholder).toBe("Choose a category"));
  expect((await pickerOf("Example Cafe")).placeholder).not.toBe("Choose a category");
});
