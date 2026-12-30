// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";

type Transaction = Schemas["TransactionResponse"];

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
const SAVINGS = { ...ACCOUNT, id: "a2", name: "Rainy day" };

const SHOP: Transaction = {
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
const CAFE: Transaction = { ...SHOP, id: "t2", merchant: "Example Cafe" };
const FILED: Transaction = { ...SHOP, id: "t3", merchant: "Example Baker", category_id: "c1" };

const GROCERIES: Schemas["CategoryResponse"] = {
  id: "c1",
  name: "Groceries",
  description: null,
  group_id: null,
  is_active: true,
  created_at: "2026-12-30T10:00:00Z",
};

/**
 * Two Accounts, the second with nothing to file, over a backend that stores
 * what is filed: a list read again no longer has it.
 */
function start(address: string, routes: Routes = {}) {
  let rows = [SHOP, CAFE, FILED];
  const left = () => rows.filter((row) => row.category_id === null);
  return startApp(address, {
    "GET /accounts": () => [ACCOUNT, SAVINGS],
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [
      { account_id: "a1", count: left().length },
      { account_id: "a2", count: 0 },
    ],
    "GET /accounts/{account_id}/transactions": () => rows,
    "GET /transactions": ({ query }) =>
      query.get("status") === "uncategorized" && query.get("account_id") === "a1" ? left() : [],
    "GET /institutions": () => [],
    "GET /categories": () => [GROCERIES],
    "GET /category-groups": () => [],
    "PATCH /transactions/{transaction_id}": ({ path, body }) => {
      rows = rows.map((row) =>
        row.id === path.transaction_id ? { ...row, category_id: body.category_id ?? null } : row,
      );
      return (
        rows.find((row) => row.id === path.transaction_id) ?? refusal(404, "transaction_not_found")
      );
    },
    ...routes,
  });
}

type User = Awaited<ReturnType<typeof start>>["user"];

function pickerOf(merchant: string) {
  return screen.findByRole<HTMLInputElement>("combobox", { name: `Category of ${merchant}` });
}

async function file(user: User, merchant: string) {
  const picker = await pickerOf(merchant);
  await waitFor(() => expect(picker.disabled).toBe(false));
  await user.click(picker);
  await user.keyboard("groc{Enter}");
}

/** An answer that waits until the test lets it go. */
function held() {
  let release = () => {};
  const until = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { until, release: () => release() };
}

/** The merchants of the rows on the page, from the top. */
function listed() {
  return screen
    .getAllByRole("combobox", { name: /^Category of/ })
    .map((picker) => picker.getAttribute("aria-label")?.replace("Category of ", ""));
}

it("leads from an Account's count to what is left, and keeps a filed row there", async () => {
  // Given an Account with two Transactions to file, and one with none.
  const { user, backend } = await start("/accounts");

  // Then only the first carries a number.
  await within(await screen.findByRole("row", { name: /Everyday/ })).findByText(/Without/);
  const [count, ...others] = screen.getAllByRole("link", { name: /Without a category/ });
  expect(count?.textContent).toBe("Without a category: 2");
  expect(others).toEqual([]);

  // When the User follows it, then the Account is open on those two.
  await user.click(count as HTMLElement);
  await pickerOf("Example Shop");
  expect(listed()).toEqual(["Example Shop", "Example Cafe"]);

  // When they file the first, then the count goes down and the row stays.
  await file(user, "Example Shop");
  expect(await screen.findByRole("radio", { name: "Without a category: 1" })).toBeDefined();
  expect(listed()).toEqual(["Example Shop", "Example Cafe"]);
  expect((await pickerOf("Example Shop")).value).toBe("Groceries");

  // And coming back to the window, which reads the rest of the page again,
  // does not ask for this list: the answer would take the row away.
  const reads = backend.sent("GET /categories").length;
  window.dispatchEvent(new Event("visibilitychange"));
  await waitFor(() => expect(backend.sent("GET /categories").length).toBeGreaterThan(reads));
  expect(backend.sent("GET /transactions")).toHaveLength(1);

  // When they look at everything and turn back, then the list is opened
  // again: the filed one is not in it.
  await user.click(screen.getByRole("radio", { name: "All" }));
  await pickerOf("Example Baker");
  expect(listed()).toEqual(["Example Shop", "Example Cafe", "Example Baker"]);
  await user.click(screen.getByRole("radio", { name: /Without a category/ }));
  await pickerOf("Example Cafe");
  expect(listed()).toEqual(["Example Cafe"]);
});

it("keeps the switch where it was over a reload, and says when nothing is left", async () => {
  // Given an Account whose last Transactions to file are being filed.
  const { user, reload } = await start("/accounts/a1");
  await pickerOf("Example Baker");
  await user.click(await screen.findByRole("radio", { name: "Without a category: 2" }));
  await file(user, "Example Shop");
  await file(user, "Example Cafe");
  await screen.findByRole("radio", { name: "Without a category" });

  // When the page is loaded again.
  await reload();

  // Then it is still on what is left, and says there is nothing.
  expect(await screen.findByText(/Nothing left to file/)).toBeDefined();
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Without a category" }).checked).toBe(
    true,
  );
});

it("shows a choice as saved though the history was asked for before it was", async () => {
  // Given a backend that is slow to save, and to read the history, which it
  // reads as it is when it is asked.
  const saving = held();
  const reading = held();
  let stored = SHOP;
  const { user, backend } = await start("/accounts/a1?show=left-to-file", {
    "PATCH /transactions/{transaction_id}": async ({ body }) => {
      await saving.until;
      stored = { ...SHOP, category_id: body.category_id ?? null };
      return stored;
    },
    "GET /accounts/{account_id}/transactions": async () => {
      const asked = stored;
      await reading.until;
      return [asked];
    },
  });

  // When the User files a Transaction and turns to everything at once, and
  // the choice is saved before the history has come.
  await file(user, "Example Shop");
  await user.click(screen.getByRole("radio", { name: "All" }));
  await waitFor(() =>
    expect(backend.sent("GET /accounts/{account_id}/transactions")).toHaveLength(1),
  );
  const counted = backend.sent("GET /accounts/left-to-file").length;
  saving.release();
  await waitFor(() =>
    expect(backend.sent("GET /accounts/left-to-file").length).toBeGreaterThan(counted),
  );
  reading.release();

  // Then the history has it.
  expect((await pickerOf("Example Shop")).value).toBe("Groceries");
});

it("counts again when the Aliases of an Account change", async () => {
  // Given a transfer to file that an Alias would make internal.
  let count = 1;
  const none = { total: 0, transfers: [] };
  const { user } = await start("/accounts", {
    "GET /accounts/left-to-file": () => [{ account_id: "a1", count }],
    "GET /accounts/aliases/names": () => [],
    "POST /accounts/aliases/preview": () => ({
      to_internal: [{ name: "Sam Example", transfers: 1 }],
      to_external: [],
      categorised: none,
      categorised_fingerprint: null,
      in_reimbursement: none,
    }),
    "PATCH /accounts/{account_id}": () => {
      count = 0;
      return SAVINGS;
    },
  });
  await screen.findByRole("link", { name: "Without a category: 1" });

  // When the User gives their other Account that Alias.
  await user.click(screen.getByRole("button", { name: "Actions for Rainy day" }));
  await user.click(await screen.findByRole("menuitem", { name: "Edit" }));
  const panel = within(await screen.findByRole("dialog", { name: "Edit account" }));
  await user.type(panel.getByRole("combobox", { name: "Aliases" }), "Sam Example{Enter}");
  await panel.findByText(/Will count as between your accounts/);
  await user.click(panel.getByRole("button", { name: "Save" }));

  // Then nothing is left to file.
  await waitFor(() =>
    expect(screen.queryByRole("link", { name: /Without a category/ })).toBeNull(),
  );
});

it("sets the day an Account is filed from, and takes it away again", async () => {
  // Given an Account filed from its beginning.
  let account = ACCOUNT;
  const { user, backend } = await start("/accounts", {
    "GET /accounts": () => [account],
    "GET /accounts/aliases/names": () => [],
    "PATCH /accounts/{account_id}": ({ body }) => {
      const { filing_start = account.filing_start, name } = body;
      account = { ...account, filing_start, name: name ?? account.name };
      return account;
    },
  });
  /** Opens the form, changes it and saves; returns what reached the backend. */
  async function edit(change: (panel: HTMLElement) => Promise<void>) {
    await user.click(await screen.findByRole("button", { name: /^Actions for/ }));
    await user.click(await screen.findByRole("menuitem", { name: "Edit" }));
    const panel = await screen.findByRole("dialog", { name: "Edit account" });
    await change(panel);
    await user.click(within(panel).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    return backend.sent("PATCH /accounts/{account_id}").at(-1)?.body;
  }

  const dayIn = (panel: HTMLElement) =>
    within(panel).getByLabelText<HTMLInputElement>("File transactions from");

  // When the User sets the day, then it is sent.
  const set = await edit((panel) => user.type(dayIn(panel), "2027-01-01"));
  expect(set).toMatchObject({ filing_start: "2027-01-01" });
  expect(set).not.toHaveProperty("name");

  // When they only rename the Account, then the form shows the day and does
  // not send it: it may have been moved in another tab since.
  const renamed = await edit(async (panel) => {
    expect(dayIn(panel).value).toBe("2027-01-01");
    await user.type(within(panel).getByLabelText(/^Name/), "!");
  });
  expect(renamed).toMatchObject({ name: "Everyday!" });
  expect(renamed).not.toHaveProperty("filing_start");

  // When they clear it, then that is said, not left out.
  const cleared = await edit((panel) =>
    user.click(within(panel).getByRole("button", { name: "Clear the date" })),
  );
  expect(cleared).toMatchObject({ filing_start: null });
});

it("shows the Accounts when what is left to file cannot be counted, and says so", async () => {
  await start("/accounts", {
    "GET /accounts/left-to-file": () => refusal(404, "http_error"),
  });

  // An Account without a number reads as one with nothing left.
  const notice = await screen.findByRole("alert");
  expect(notice.textContent).toContain("Could not count the transactions without a category");
  expect(screen.getByRole("link", { name: "Everyday" })).toBeDefined();
});
