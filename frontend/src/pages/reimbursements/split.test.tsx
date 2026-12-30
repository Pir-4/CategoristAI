// @vitest-environment jsdom

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";

type Transaction = Schemas["TransactionResponse"];
type Reimbursement = Schemas["ReimbursementResponse"];

const ACCOUNT: Schemas["AccountResponse"] = {
  id: "a1",
  name: "Everyday",
  institution: "revolut",
  product: "Current",
  currency: "GBP",
  aliases: [],
  filing_start: null,
  is_active: true,
  draft_batch_id: null,
};

const TRANSFER: Transaction = {
  id: "t1",
  account_id: "a1",
  batch_id: "b1",
  start_date: "2026-11-29T18:05:00",
  completed_date: "2026-12-01T06:10:00",
  amount: "-100.00",
  fee: "0.00",
  merchant: "Sam Example",
  category_id: null,
  reimbursement_id: null,
  bank_state: "settled",
  status: "uncategorized",
  reported_balance: null,
  transaction_type: "external_transfer",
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

const PURCHASE: Schemas["PurchaseResponse"] = {
  id: "p1",
  amount: "60.00",
  category_id: "c1",
  date: "2026-11-29",
  merchant: null,
  description: null,
};

/** A later one that made up for what `TRANSFER` fell short of, from another Account. */
const TOP_UP: Transaction = {
  ...TRANSFER,
  id: "t2",
  account_id: "a2",
  start_date: "2026-12-05T09:30:00",
  amount: "-30.00",
};

/** The Reimbursement of `TRANSFER`, or of these, with purchases that leave this much. */
function splitInto(
  purchases: Schemas["PurchaseResponse"][],
  remainder: string,
  transfers = [TRANSFER],
): Reimbursement {
  const settled = remainder === "0.00";
  return {
    id: "r1",
    note: null,
    created_at: "2026-12-30T10:00:00Z",
    currency: "GBP",
    transfers: transfers.map((each) => ({
      ...each,
      reimbursement_id: "r1",
      status: settled ? "categorized" : "uncategorized",
    })),
    purchases,
    transfers_total: transfers.length === 1 ? "100.00" : "130.00",
    // Not read by the page.
    purchases_total: "0.00",
    remainder,
    settled,
  };
}

/** What is left to file on an Account whose only row there is `TRANSFER`, split or not. */
function openLeftToFile(stored: () => Reimbursement | null, routes: Routes = {}) {
  const row = () => stored()?.transfers[0] ?? TRANSFER;
  return startApp("/accounts/a1?show=left-to-file", {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [
      { account_id: "a1", count: row().status === "categorized" ? 0 : 1 },
    ],
    "GET /transactions": () => [row()],
    "GET /institutions": () => [],
    "GET /categories": () => [GROCERIES],
    "GET /category-groups": () => [],
    "GET /reimbursements": () => [stored()].filter((each) => each !== null),
    ...routes,
  });
}

type User = Awaited<ReturnType<typeof startApp>>["user"];

function openPanel() {
  return screen.findByRole("dialog", { name: "Split a transfer" }).then(within);
}

async function enterPurchase(user: User, amount: string) {
  const panel = await openPanel();
  if (amount !== "") {
    await user.type(await panel.findByRole("textbox", { name: "Amount" }), amount);
  }
  const picker = panel.getByRole<HTMLInputElement>("combobox", { name: "Category" });
  await waitFor(() => expect(picker.disabled).toBe(false));
  await user.click(picker);
  await user.keyboard("groc{Enter}");
  await user.click(panel.getByRole("button", { name: "Add purchase" }));
}

it("changes nothing when the panel is closed before the first purchase", async () => {
  // Given a transfer to file, and its panel with a purchase half entered.
  const { user, backend } = await openLeftToFile(() => null);
  await user.click(await screen.findByRole("button", { name: "Split Sam Example" }));
  const panel = await openPanel();
  await user.type(await panel.findByRole("textbox", { name: "Amount" }), "60");

  // When the User closes it.
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  // Then nothing was sent, and the transfer can be filed as before.
  expect(backend.sent("POST /reimbursements")).toEqual([]);
  expect(screen.getByRole("combobox", { name: "Category of Sam Example" })).toBeDefined();
});

it("says what is left after each purchase, until the transfer reads as split", async () => {
  // Given a transfer of 100.00 to file, and a backend that keeps its split.
  let stored: Reimbursement | null = null;
  const { user, backend } = await openLeftToFile(() => stored, {
    "POST /reimbursements": () => {
      stored = splitInto([PURCHASE], "40.00");
      return stored;
    },
    "POST /reimbursements/{reimbursement_id}/purchases": () => {
      stored = splitInto([PURCHASE, { ...PURCHASE, id: "p2", amount: "40.00" }], "0.00");
      return stored;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Split Sam Example" }));
  const panel = await openPanel();
  await panel.findByText("Left to account for: £100.00 of £100.00");

  // When the first purchase is saved, then the split is created with it, on
  // the day of the transfer, and the panel and the row say what is left.
  await enterPurchase(user, "60");
  await panel.findByText("Left to account for: £40.00 of £100.00");
  expect(backend.sent("POST /reimbursements").map((each) => each.body)).toEqual([
    {
      transfer_ids: ["t1"],
      purchases: [
        {
          amount: "60",
          category_id: "c1",
          date: "2026-11-29",
          merchant: null,
          description: null,
        },
      ],
    },
  ]);
  expect(screen.getByText("Split, £40.00 left to account for")).toBeDefined();
  expect(screen.getByText("Without a category: 1")).toBeDefined();

  // When the second accounts for the rest, then the row stays and reads as
  // split, and nothing is left to file.
  await enterPurchase(user, "40");
  await panel.findByText("All £100.00 is accounted for.");
  expect(
    backend.sent("POST /reimbursements/{reimbursement_id}/purchases").map((each) => each.body),
  ).toMatchObject([{ amount: "40" }]);
  await user.click(await panel.findByRole("button", { name: "Done" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByText("Split")).toBeDefined();
  expect(screen.queryByText(/left to account for/)).toBeNull();
  await waitFor(() => expect(screen.queryByText("Without a category: 1")).toBeNull());

  // And its purchases are one click away.
  await user.click(screen.getByRole("button", { name: "Purchases of Sam Example" }));
  const reopened = await openPanel();
  expect(await reopened.findAllByRole("listitem")).toHaveLength(2);
});

it("keeps a refused purchase in the form, and says why", async () => {
  const { user } = await openLeftToFile(() => null, {
    "POST /reimbursements": () => refusal(409, "reimbursement_purchases_exceed_transfers"),
  });
  await user.click(await screen.findByRole("button", { name: "Split Sam Example" }));

  await enterPurchase(user, "100.01");

  const panel = await openPanel();
  expect(await panel.findByText("reimbursement_purchases_exceed_transfers")).toBeDefined();
  expect(panel.getByRole<HTMLInputElement>("textbox", { name: "Amount" }).value).toBe("100.01");
});

it("reads an amount set in one go as it is meant, or refuses it in words", async () => {
  // Given a transfer being split, and its panel with a Category chosen.
  const { user, backend } = await openLeftToFile(() => null, {
    "POST /reimbursements": () => refusal(409, "reimbursement_purchases_exceed_transfers"),
  });
  await user.click(await screen.findByRole("button", { name: "Split Sam Example" }));
  const panel = await openPanel();
  const amount = await panel.findByRole<HTMLInputElement>("textbox", { name: "Amount" });
  const sent = () => backend.sent("POST /reimbursements").map((each) => each.body.purchases?.[0]);

  // When the browser fills in one that can be read two ways, then it is left
  // as it is, the page says so, and nothing is sent.
  fireEvent.change(amount, { target: { value: "1,234" } });
  await enterPurchase(user, "");
  expect(amount.value).toBe("1,234");
  expect(amount.getAttribute("aria-invalid")).toBe("true");
  expect(sent()).toEqual([]);

  // When it is one that cannot, pasted or typed, then that number is sent.
  await user.clear(amount);
  await user.click(amount);
  await user.paste("1 279,21");
  await enterPurchase(user, "");
  await waitFor(() => expect(sent()).toMatchObject([{ amount: "1279.21" }]));
  await user.clear(amount);
  // What is no part of an amount does not get in, a third decimal included.
  await enterPurchase(user, "2a79,.213");
  await waitFor(() => expect(sent()).toMatchObject([{}, { amount: "279.21" }]));
});

it("says that the purchases go before it undoes a split", async () => {
  // Given a transfer split in part.
  let stored: Reimbursement | null = splitInto([PURCHASE], "40.00");
  const { user, backend } = await openLeftToFile(() => stored, {
    "DELETE /reimbursements/{reimbursement_id}": () => {
      stored = null;
      return undefined;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Purchases of Sam Example" }));
  const panel = await openPanel();

  // When the User asks to undo it, then it is only asked about.
  await user.click(await panel.findByRole("button", { name: "Undo split" }));
  await panel.findByText(/purchases listed here will be deleted/);
  expect(backend.sent("DELETE /reimbursements/{reimbursement_id}")).toEqual([]);

  // When they agree, then it is gone, and the row is an ordinary one again,
  // with the focus on it.
  await user.click(panel.getByRole("button", { name: "Delete purchases and undo" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  const offer = await screen.findByRole("button", { name: "Split Sam Example" });
  await waitFor(() => expect(document.activeElement).toBe(offer));
  expect(await screen.findByRole("combobox", { name: "Category of Sam Example" })).toBeDefined();
  expect(backend.sent("DELETE /reimbursements/{reimbursement_id}")).toMatchObject([
    { path: { reimbursement_id: "r1" } },
  ]);
});

it("corrects a purchase, and undoes the split with the last one deleted", async () => {
  // Given a transfer split into one purchase, with its shop.
  let stored: Reimbursement | null = splitInto([{ ...PURCHASE, merchant: "Boots" }], "40.00");
  const { user, backend } = await openLeftToFile(() => stored, {
    "PATCH /reimbursements/{reimbursement_id}/purchases/{purchase_id}": () => {
      stored = splitInto([{ ...PURCHASE, amount: "50.00" }], "50.00");
      return stored;
    },
    "DELETE /reimbursements/{reimbursement_id}/purchases/{purchase_id}": () => {
      stored = splitInto([], "100.00");
      return stored;
    },
    "DELETE /reimbursements/{reimbursement_id}": () => {
      stored = null;
      return undefined;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Purchases of Sam Example" }));
  const panel = await openPanel();

  // When the User corrects the amount and empties the shop.
  await user.click(await panel.findByRole("button", { name: "Edit Groceries, £60.00" }));
  const amount = panel.getByRole("textbox", { name: "Amount" });
  await user.clear(amount);
  await user.type(amount, "50");
  await user.clear(panel.getByRole("textbox", { name: /Shop/ }));
  // Enter after a misspelt Category must not send it with the old one.
  await user.click(panel.getByRole("combobox", { name: "Category" }));
  await user.keyboard("Grocreies{Enter}");
  await user.click(panel.getByRole("button", { name: "Save" }));

  // Then that is sent, and what is left follows.
  await panel.findByText("Left to account for: £50.00 of £100.00");
  expect(
    backend.sent("PATCH /reimbursements/{reimbursement_id}/purchases/{purchase_id}"),
  ).toMatchObject([{ path: { purchase_id: "p1" }, body: { amount: "50", merchant: null } }]);

  // When they delete it, then no split without a purchase stays behind: it
  // would keep the transfer from being filed.
  await user.click(await panel.findByRole("button", { name: "Delete Groceries, £50.00" }));
  await panel.findByText("Left to account for: £100.00 of £100.00");
  expect(backend.sent("DELETE /reimbursements/{reimbursement_id}")).toHaveLength(1);
  expect(document.activeElement).toBe(panel.getByRole("textbox", { name: "Amount" }));
  expect(screen.getByRole("combobox", { name: "Category of Sam Example" })).toBeDefined();
});

it("keeps a purchase added elsewhere when the only one on the page is deleted", async () => {
  // Given a split read with one purchase, and another device that has added a second.
  const elsewhere = { ...PURCHASE, id: "p2", amount: "15.00" };
  const { user, backend } = await openLeftToFile(() => splitInto([PURCHASE], "40.00"), {
    "DELETE /reimbursements/{reimbursement_id}/purchases/{purchase_id}": () =>
      splitInto([elsewhere], "85.00"),
  });
  await user.click(await screen.findByRole("button", { name: "Purchases of Sam Example" }));
  const panel = await openPanel();

  // When the User deletes the one they see.
  await user.click(await panel.findByRole("button", { name: "Delete Groceries, £60.00" }));

  // Then that one is gone, and the split stays with the other.
  await panel.findByRole("button", { name: "Delete Groceries, £15.00" });
  expect(
    backend.sent("DELETE /reimbursements/{reimbursement_id}/purchases/{purchase_id}"),
  ).toMatchObject([{ path: { purchase_id: "p1" } }]);
  expect(backend.sent("DELETE /reimbursements/{reimbursement_id}")).toEqual([]);
});

it("says that a split without purchases is still there when it could not be undone", async () => {
  // Given a backend that deletes the last purchase, but not the split after it.
  let stored = splitInto([PURCHASE], "40.00");
  const { user } = await openLeftToFile(() => stored, {
    "DELETE /reimbursements/{reimbursement_id}/purchases/{purchase_id}": () => {
      stored = splitInto([], "100.00");
      return stored;
    },
    "DELETE /reimbursements/{reimbursement_id}": () => refusal(500, "internal_error"),
  });
  await user.click(await screen.findByRole("button", { name: "Purchases of Sam Example" }));
  const panel = await openPanel();

  await user.click(await panel.findByRole("button", { name: "Delete Groceries, £60.00" }));

  // Then the purchase is gone, and the way out of what is left is named.
  await panel.findByText(/no purchases left/);
  expect(panel.queryByRole("listitem")).toBeNull();
  expect(panel.getByRole("button", { name: "Undo split" })).toBeDefined();
});

it("keeps a transfer split when the answer about its Note comes after", async () => {
  // Given a Note saved by a backend whose answer is slow to come.
  let answer = () => {};
  let stored: Reimbursement | null = null;
  const { user } = await openLeftToFile(() => stored, {
    "PATCH /transactions/{transaction_id}": async ({ body }) => {
      await new Promise<void>((resolve) => {
        answer = resolve;
      });
      return { ...TRANSFER, note: body.note ?? null };
    },
    "POST /reimbursements": () => {
      stored = splitInto([PURCHASE], "40.00");
      return stored;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Add a note" }));
  await user.keyboard("For the trip{Enter}");

  // When the transfer is split before it does.
  await user.click(screen.getByRole("button", { name: "Split Sam Example" }));
  await enterPurchase(user, "60");
  await screen.findByText("Split, £40.00 left to account for");
  answer();

  // Then the row has the Note, and is still split.
  await screen.findByRole("button", { name: "Edit note" });
  expect(screen.getByText("Split, £40.00 left to account for")).toBeDefined();
});

it("asks to clear the Category of a filed transfer before splitting it", async () => {
  // Given a transfer filed under a Category.
  let row: Transaction = { ...TRANSFER, category_id: "c1", status: "categorized" };
  const { user, backend } = await openLeftToFile(() => null, {
    "GET /transactions": () => [row],
    "PATCH /transactions/{transaction_id}": ({ body }) => {
      row = { ...row, category_id: body.category_id ?? null, status: "uncategorized" };
      return row;
    },
  });

  // When the User wants to split it, then no purchase can be entered yet.
  await user.click(await screen.findByRole("button", { name: "Split Sam Example" }));
  const panel = await openPanel();
  const clear = await panel.findByRole("button", { name: "Clear the category" });
  expect(panel.queryByRole("textbox", { name: "Amount" })).toBeNull();
  expect(backend.sent("PATCH /transactions/{transaction_id}")).toEqual([]);

  // When they clear it, then one can.
  await user.click(clear);
  expect(await panel.findByRole("textbox", { name: "Amount" })).toBeDefined();
  expect(backend.sent("PATCH /transactions/{transaction_id}")).toMatchObject([
    { path: { transaction_id: "t1" }, body: { category_id: null } },
  ]);
});

it("offers to split only money sent to someone", async () => {
  // Given a purchase, money that came in, one between the User's own Accounts
  // and a transfer that never went through, beside one that did.
  await openLeftToFile(() => null, {
    "GET /transactions": () => [
      { ...TRANSFER, id: "t2", merchant: "Example Shop", transaction_type: "expense" },
      { ...TRANSFER, id: "t3", merchant: "Pat Example", amount: "100.00" },
      { ...TRANSFER, id: "t4", merchant: "To Savings", transaction_type: "internal_transfer" },
      { ...TRANSFER, id: "t5", merchant: "Kim Example", bank_state: "reverted" },
      TRANSFER,
    ],
  });

  const offers = await screen.findAllByRole("button", { name: /^Split/ });
  expect(offers.map((each) => each.getAttribute("aria-label"))).toEqual(["Split Sam Example"]);
});

it("does not ask about a split transfer from before the Filing Start", async () => {
  // Given an Account filed from the day after a transfer split in part.
  const split = splitInto([PURCHASE], "40.00");
  const { user } = await openLeftToFile(() => split, {
    "GET /accounts": () => [{ ...ACCOUNT, filing_start: "2026-11-30" }],
    "GET /accounts/left-to-file": () => [{ account_id: "a1", count: 0 }],
    "GET /transactions": () => [],
    "GET /accounts/{account_id}/transactions": () => split.transfers,
  });

  // Then its row in the whole history says that it is split, and asks for nothing.
  await user.click(await screen.findByRole("radio", { name: "All" }));
  expect(await screen.findByText("Split in part")).toBeDefined();
  expect(screen.queryByText(/left to account for/)).toBeNull();
});

const JOINT = { ...ACCOUNT, id: "a2", name: "Joint" };

it("offers what else is left to file, from any Account, and adds it to the split", async () => {
  // Given a transfer of 100.00 split in part, and what is left to file on every
  // Account: beside it and a top-up, nothing that could join.
  let stored = splitInto([PURCHASE], "40.00");
  const { user, backend } = await openLeftToFile(() => stored, {
    "GET /accounts": () => [
      ACCOUNT,
      JOINT,
      { ...ACCOUNT, id: "a3", name: "Trip", currency: "EUR" },
    ],
    "GET /transactions": ({ query }) =>
      query.has("account_id")
        ? stored.transfers.filter((each) => each.account_id === query.get("account_id"))
        : [
            { ...TOP_UP, id: "t3", account_id: "a3", merchant: "In euros" },
            { ...TOP_UP, id: "t4", merchant: "A shop", transaction_type: "expense" },
            { ...TOP_UP, id: "t5", merchant: "Came in", amount: "30.00" },
            { ...TOP_UP, id: "t6", merchant: "Split already", reimbursement_id: "r2" },
            TOP_UP,
            { ...TOP_UP, id: "t7", merchant: "Older", start_date: "2026-11-30T00:00:00" },
            ...stored.transfers,
          ],
    "GET /accounts/{account_id}/transactions": () =>
      stored.transfers.filter((each) => each.account_id === "a2"),
    "POST /reimbursements/{reimbursement_id}/transfers": () => {
      stored = splitInto([PURCHASE], "70.00", [TRANSFER, TOP_UP]);
      return stored;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Purchases of Sam Example" }));
  const panel = await openPanel();

  // When the User asks to add another one, then those that can join are
  // offered in the backend's order, each with its Account.
  await user.click(await panel.findByRole("button", { name: "Add another transfer" }));
  const offers = await screen.findAllByRole("option");
  expect(offers.map((each) => each.textContent)).toEqual([
    expect.stringMatching(/Sam Example.*Joint.*£30\.00/),
    expect.stringMatching(/Older.*Joint/),
  ]);
  expect(backend.sent("GET /transactions").at(-1)?.query.toString()).toBe("status=uncategorized");

  // When they choose the top-up, then it joins, and what is left counts both.
  await user.keyboard("sam{Enter}");
  await panel.findByText("Left to account for: £70.00 of £130.00");
  expect(backend.sent("POST /reimbursements/{reimbursement_id}/transfers")).toMatchObject([
    { path: { reimbursement_id: "r1" }, body: { transaction_id: "t2" } },
  ]);
  expect(document.activeElement).toBe(panel.getByRole("textbox", { name: "Amount" }));

  // And on the page of its own Account the top-up leads to the same split.
  await user.keyboard("{Escape}");
  await user.click(screen.getByRole("link", { name: "Accounts" }));
  await user.click(await screen.findByRole("link", { name: "Joint" }));
  await user.click(await screen.findByRole("button", { name: "Purchases of Sam Example" }));
  const other = await openPanel();
  expect(await other.findByText("Left to account for: £70.00 of £130.00")).toBeDefined();
});

it("sends a second transfer chosen before the first purchase together with it", async () => {
  // Given a transfer of 100.00, and an earlier one of 30.00.
  const earlier = {
    ...TOP_UP,
    account_id: "a1",
    merchant: "Kim Example",
    start_date: "2026-11-20T09:30:00",
  };
  let stored: Reimbursement | null = null;
  const { user, backend } = await openLeftToFile(() => stored, {
    "GET /transactions": () => stored?.transfers ?? [TRANSFER, earlier],
    "POST /reimbursements": () => {
      stored = splitInto([{ ...PURCHASE, amount: "130.00" }], "0.00", [earlier, TRANSFER]);
      return stored;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Split Sam Example" }));
  const panel = await openPanel();

  // When the User adds it with a purchase half entered, then nothing is sent.
  await user.type(await panel.findByRole("textbox", { name: "Amount" }), "13");
  await user.click(panel.getByRole("button", { name: "Add another transfer" }));
  await user.click(await screen.findByRole("option"));
  await panel.findByText("Left to account for: £130.00 of £130.00");
  expect(backend.sent("POST /reimbursements")).toEqual([]);

  // When the purchase is saved, then the split is made of both, and the
  // purchase is on the day of the earlier one.
  await enterPurchase(user, "0");
  await panel.findByText("All £130.00 is accounted for.");
  expect(backend.sent("POST /reimbursements").map((each) => each.body)).toMatchObject([
    { transfer_ids: ["t1", "t2"], purchases: [{ amount: "130", date: "2026-11-20" }] },
  ]);
});

it("takes a transfer out of a split, or says why it cannot", async () => {
  // Given a split of two transfers, both in the list.
  const both = [TRANSFER, { ...TOP_UP, account_id: "a1", merchant: "Kim Example" }];
  let stored = splitInto([{ ...PURCHASE, amount: "100.00" }], "30.00", both);
  let refused = true;
  const { user } = await openLeftToFile(() => stored, {
    "GET /transactions": () => stored.transfers,
    "DELETE /reimbursements/{reimbursement_id}/transfers/{transaction_id}": ({ path }) => {
      if (refused) {
        return refusal(409, "reimbursement_purchases_exceed_transfers");
      }
      expect(path).toEqual({ reimbursement_id: "r1", transaction_id: "t2" });
      stored = splitInto(stored.purchases, "0.00");
      return stored;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Purchases of Sam Example" }));
  const panel = await openPanel();

  // When the backend refuses, then the page says why, and the split is as it was.
  const takeOut = await panel.findByRole("button", { name: "Take out Kim Example, £30.00" });
  await user.click(takeOut);
  await panel.findByText("reimbursement_purchases_exceed_transfers");
  expect(panel.getByText("Left to account for: £30.00 of £130.00")).toBeDefined();

  // When it does not, then what is left follows, and the row in the list is an
  // ordinary transfer again. The last one of a split cannot be taken out.
  refused = false;
  await user.click(takeOut);
  await panel.findByText("All £100.00 is accounted for.");
  expect(panel.queryByRole("button", { name: /^Take out/ })).toBeNull();
  expect(screen.getByRole("button", { name: "Split Kim Example" })).toBeDefined();
  expect(screen.getByRole("combobox", { name: "Category of Kim Example" })).toBeDefined();
});

it("says that several transfers are released before it deletes their only purchase", async () => {
  // Given a split of two transfers with one purchase.
  const both = [TRANSFER, { ...TOP_UP, account_id: "a1", merchant: "Kim Example" }];
  let stored: Reimbursement | null = splitInto([PURCHASE], "70.00", both);
  const { user, backend } = await openLeftToFile(() => stored, {
    "GET /transactions": () => stored?.transfers ?? both,
    "DELETE /reimbursements/{reimbursement_id}/purchases/{purchase_id}": () => {
      stored = splitInto([], "130.00", both);
      return stored;
    },
    "DELETE /reimbursements/{reimbursement_id}": () => {
      stored = null;
      return undefined;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Purchases of Sam Example" }));
  const panel = await openPanel();

  // When the User deletes it, then they are only asked.
  await user.click(await panel.findByRole("button", { name: "Delete Groceries, £60.00" }));
  await panel.findByText(/all its transfers will be ordinary ones again/);
  expect(backend.sent("DELETE /reimbursements/{reimbursement_id}")).toEqual([]);
  expect(backend.sent("DELETE /reimbursements/{reimbursement_id}/purchases/{purchase_id}")).toEqual(
    [],
  );

  // When they agree, then the split is gone from both rows.
  await user.click(panel.getByRole("button", { name: "Delete purchases and undo" }));
  await panel.findByText("Left to account for: £100.00 of £100.00");
  expect(screen.getAllByRole("button", { name: /^Split / })).toHaveLength(2);
});
