// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import type { Routes } from "../../testing/backend";
import { ACCOUNT, GROCERIES, STATISTICS, TRANSACTION } from "../../testing/fixtures";

type Entry = Schemas["StatisticsEntryResponse"];

const FUN = { ...GROCERIES, id: "c2", name: "Fun" };
const JOINT = { ...ACCOUNT, id: "a2", name: "Joint" };

const SHOP: Entry = {
  kind: "transaction",
  day: "2026-04-10",
  amount: "12.00",
  whole: null,
  transaction: { ...TRANSACTION, account_id: "a2", category_id: "c1", note: "For the picnic" },
  purchase: null,
};

const MARKET: Schemas["PurchaseResponse"] = {
  id: "p1",
  amount: "60.00",
  category_id: "c1",
  date: "2026-04-08",
  merchant: "Example Market",
  description: null,
};
const BAKERY = { ...MARKET, id: "p2", amount: "5.00", merchant: "Example Bakery" };

/** A transfer of 100.00 that paid back a purchase of 60.00. */
const SPLIT: Schemas["ReimbursementResponse"] = {
  id: "r1",
  note: null,
  created_at: "2026-12-30T10:00:00Z",
  currency: "GBP",
  transfers: [
    {
      ...TRANSACTION,
      id: "t2",
      merchant: "Sam Example",
      amount: "-100.00",
      transaction_type: "external_transfer",
      reimbursement_id: "r1",
    },
  ],
  purchases: [MARKET],
  transfers_total: "100.00",
  purchases_total: "60.00",
  remainder: "40.00",
  settled: false,
};

function entryOf(split: typeof SPLIT, purchase: Entry["purchase"], amount: string): Entry {
  const [transaction = TRANSACTION] = split.transfers;
  return {
    kind: purchase ? "purchase" : "remainder",
    day: purchase?.date ?? "2026-04-10",
    amount,
    whole: null,
    transaction,
    purchase,
  };
}

/** A line with this much in April and in the year. */
function april(amount: string) {
  return {
    figures: STATISTICS.columns.map(({ has_data }, index) =>
      has_data ? (index === 3 ? amount : "0.00") : null,
    ),
    total: amount,
  };
}

/** Groceries, alone in no group, have this much in April. */
function spent(amount: string): typeof STATISTICS {
  const line = april(amount);
  return {
    ...STATISTICS,
    spending: {
      ...line,
      groups: [
        {
          ...line,
          group_id: null,
          name: null,
          categories: [{ ...line, category_id: "c1", name: "Groceries" }],
        },
      ],
    },
  };
}

function start(address: string, routes: Routes) {
  return startApp(address, {
    "GET /accounts": () => [ACCOUNT, JOINT],
    "GET /accounts/left-to-file": () => [{ account_id: "a1", count: 0 }],
    "GET /categories": () => [GROCERIES, FUN],
    "GET /category-groups": () => [],
    "GET /reimbursements": () => [SPLIT],
    "GET /statistics": () => STATISTICS,
    ...routes,
  });
}

type User = Awaited<ReturnType<typeof start>>["user"];

/** Opens the figure of this column of a row, by its place, and returns the panel. */
async function open(user: User, row: RegExp, figure: string) {
  const cells = within(await screen.findByRole("row", { name: row }));
  await user.click(cells.getByRole("button", { name: figure }));
  return within(await screen.findByRole("dialog"));
}

it("lists what a figure is made of, and keeps a row there whose Category was changed", async () => {
  // Given 12.00 of Groceries in April, over a backend that stores what is filed.
  let filed: Entry[] = [SHOP];
  const { user, backend } = await start("/statistics", {
    "GET /statistics": () => spent(filed.length === 0 ? "0.00" : "12.00"),
    "GET /statistics/entries": () => filed,
    "PATCH /transactions/{transaction_id}": () => {
      filed = [];
      return { ...SHOP.transaction, category_id: "c2" };
    },
  });

  // When the User opens April, then it has the Account and the Note.
  const panel = await open(user, /^Groceries/, "12.00");
  await panel.findByText("Example Shop");
  expect(screen.getByRole("dialog", { name: "Groceries" })).toBeDefined();
  panel.getByText("April 2026: £12.00");
  panel.getByText(/Joint/);
  panel.getByText("For the picnic");

  // When they change its Category, then the figure is read again, and the row
  // is still there with the new one.
  const picker = panel.getByRole<HTMLInputElement>("combobox", {
    name: "Category of Example Shop",
  });
  await waitFor(() => expect(picker.value).toBe("Groceries"));
  await user.click(picker);
  await user.clear(picker);
  await user.keyboard("fun{Enter}");
  await panel.findByText("April 2026: £0.00");
  expect(backend.sent("PATCH /transactions/{transaction_id}").map((each) => each.body)).toEqual([
    { category_id: "c2" },
  ]);
  expect(picker.value).toBe("Fun");
  expect(backend.sent("GET /statistics/entries")).toHaveLength(1);
});

/** The input of this Transaction's picker, once it says what is chosen. */
async function pickerOf(panel: Awaited<ReturnType<typeof open>>, merchant: string, chosen: string) {
  const picker = await panel.findByRole<HTMLInputElement>("combobox", {
    name: `Category of ${merchant}`,
  });
  await waitFor(() => expect(picker.value).toBe(chosen));
  return picker;
}

const CAFE: Entry = {
  ...SHOP,
  transaction: { ...SHOP.transaction, id: "t9", merchant: "Example Cafe" },
};
const UNFILED = [SHOP, CAFE].map((entry) => ({
  ...entry,
  transaction: { ...entry.transaction, category_id: null },
}));

it.each([
  {
    list: "stays where a Category was corrected",
    row: /^Groceries/,
    entries: [SHOP, CAFE],
    chosen: "Groceries",
    next: "Example Shop",
  },
  {
    list: "goes on to the next row where money is being filed",
    row: /^Without a category, went out/,
    entries: UNFILED,
    chosen: "",
    next: "Example Cafe",
  },
])("$list", async ({ row, entries, chosen, next }) => {
  // Given a list of two.
  const { user } = await start("/statistics", {
    "GET /statistics": () => ({
      ...spent("12.00"),
      not_filed: { money_in: april("0.00"), money_out: april("12.00") },
    }),
    "GET /statistics/entries": () => entries,
    "PATCH /transactions/{transaction_id}": () => ({ ...SHOP.transaction, category_id: "c2" }),
  });
  const panel = await open(user, row, "12.00");

  // When the first is filed under another Category.
  const picker = await pickerOf(panel, "Example Shop", chosen);
  await user.click(picker);
  await user.keyboard("fun{Enter}");

  // Then the focus is where the User's next step is, and one list at most opens.
  const focused = await pickerOf(panel, next, next === "Example Shop" ? "Fun" : chosen);
  expect(document.activeElement).toBe(focused);
  expect(screen.queryAllByRole("listbox")).toHaveLength(next === "Example Shop" ? 0 : 1);
});

// What a list keeps though its figure no longer has it, told by the row and the
// Category it has now: Fun is income in a group of its own, and Hobby is hidden.
const HIDDEN_ONE = "00000000-0000-4000-8000-000000000002";
it.each([
  { figure: "3.00", under: "Fun", isIn: false },
  { figure: "2.00", under: "Home rent", isIn: true },
  { figure: "2.00", under: "Fun", isIn: false },
  { figure: "1.00", under: "Home rent", isIn: true },
  { figure: "1.00", under: "Fun", isIn: false },
  { figure: "1.00", under: "Hobby", isIn: false },
  { figure: "9.00", under: "Groceries", isIn: false },
])(
  "says of a row filed under $under whether $figure still has it",
  async ({ figure, under, isIn }) => {
    // Given a page with one of every row.
    const categories = [
      { ...GROCERIES, group_id: "g1" },
      { ...GROCERIES, id: "c3", name: "Home rent", group_id: "g1" },
      { ...FUN, kind: "income" as const, group_id: "g1" },
      { ...GROCERIES, id: HIDDEN_ONE, name: "Hobby" },
    ];
    const isFiling = figure === "9.00";
    const { user } = await start(`/statistics?hidden_category_id=${HIDDEN_ONE}`, {
      "GET /statistics": () => EVERY_ROW,
      "GET /categories": () => categories,
      "GET /statistics/entries": () => (isFiling ? UNFILED.slice(0, 1) : [SHOP]),
      "PATCH /transactions/{transaction_id}": ({ body }) => ({
        ...SHOP.transaction,
        category_id: body.category_id ?? null,
      }),
    });
    await user.click(await screen.findByRole("button", { name: figure }));
    const panel = within(await screen.findByRole("dialog"));
    const picker = await pickerOf(panel, "Example Shop", isFiling ? "" : "Groceries");
    expect(panel.queryByText("Not in this figure any more")).toBeNull();

    // When its row is filed under another Category.
    await user.click(picker);
    await user.keyboard(`${under}{Enter}`);

    // Then the row stays, and says so when it is out.
    await pickerOf(panel, "Example Shop", under);
    if (isIn) {
      await waitFor(() => expect(picker.disabled).toBe(false));
      expect(panel.queryByText("Not in this figure any more")).toBeNull();
    } else {
      await panel.findByText("Not in this figure any more");
    }
  },
);

it("reads a figure again when it is opened again", async () => {
  // Given a figure that was opened and closed.
  const { user, backend } = await start("/statistics", {
    "GET /statistics/entries": () => [SHOP],
  });
  await (await open(user, /^Groceries/, "12.00")).findByText("Example Shop");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  // When it is opened again.
  await open(user, /^Groceries/, "12.00");

  // Then what was listed before is not taken for what is there now.
  await waitFor(() => expect(backend.sent("GET /statistics/entries")).toHaveLength(2));
});

it("leads from a purchase and from the rest of a transfer to their split", async () => {
  // Given a figure with a purchase of a split, and the rest of it not filed.
  let split = SPLIT;
  const { user } = await start("/statistics", {
    "GET /statistics": () => ({
      ...spent("60.00"),
      not_filed: { money_in: april("0.00"), money_out: april("40.00") },
    }),
    "GET /statistics/entries": ({ query }) =>
      query.get("row") === "not_filed_out"
        ? [entryOf(split, null, "40.00")]
        : split.purchases.map((each) => entryOf(split, each, each.amount)),
    "GET /reimbursements": () => [split],
    "PATCH /reimbursements/{reimbursement_id}/purchases/{purchase_id}": () => {
      split = {
        ...SPLIT,
        purchases: [{ ...MARKET, amount: "70.00", category_id: "c2" }],
        remainder: "30.00",
      };
      return split;
    },
  });

  // When the User opens the purchase, then it is one, with its own Category
  // and no picker, and its button opens the split.
  const panel = await open(user, /^Groceries/, "60.00");
  await panel.findByText("Example Market");
  panel.getByText(/Groceries/, { selector: "td *" });
  expect(panel.queryByRole("combobox")).toBeNull();
  await user.click(panel.getByRole("button", { name: "Purchases of Sam Example" }));
  const splitPanel = within(await screen.findByRole("dialog", { name: "Split a transfer" }));

  // When they correct it there, then the list has it as it now is, in its place.
  await user.click(await splitPanel.findByRole("button", { name: /^Edit Groceries/ }));
  const amount = splitPanel.getByRole("textbox", { name: "Amount" });
  await user.clear(amount);
  await user.type(amount, "70");
  await user.click(splitPanel.getByRole("button", { name: "Save" }));
  await splitPanel.findByRole("button", { name: /^Edit Fun/ });
  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "Split a transfer" })).toBeNull(),
  );
  await panel.findByText("£70.00");
  panel.getByText(/Fun/, { selector: "td *" });
  // And the focus goes back the way it came: to that button, then to the figure.
  await waitFor(() =>
    expect(document.activeElement).toBe(
      panel.getByRole("button", { name: "Purchases of Sam Example" }),
    ),
  );
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(document.activeElement?.textContent).toBe("60.00");

  // And the rest of the transfer leads there too.
  const rest = await open(user, /^Without a category, went out/, "40.00");
  await user.click(await rest.findByRole("button", { name: "Purchases of Sam Example" }));
  await screen.findByRole("dialog", { name: "Split a transfer" });
});

// A split changed from the list of a figure it is in: what is gone leaves the
// list, and a transfer that is no longer split is left to file, all of it.
it.each([
  {
    change: "a purchase deleted",
    row: /^Groceries/,
    figure: "60.00",
    act: { button: /^Delete Groceries, £60/ },
    listed: ["Example Bakery"],
  },
  {
    change: "the split undone, in the list of a purchase",
    row: /^Groceries/,
    figure: "60.00",
    act: { button: "Undo split", confirm: "Delete purchases and undo" },
    listed: [],
  },
  {
    change: "the split undone, in the list of what is not filed",
    row: /^Without a category, went out/,
    figure: "40.00",
    act: { button: "Undo split", confirm: "Delete purchases and undo" },
    listed: ["Sam Example", "£100.00"],
  },
])("shows what is left of a list after $change", async ({ row, figure, act, listed }) => {
  // Given a split of two purchases, and the list of a figure it is in.
  const split = { ...SPLIT, purchases: [MARKET, BAKERY] };
  const { user } = await start("/statistics", {
    "GET /statistics": () => ({
      ...spent("60.00"),
      not_filed: { money_in: april("0.00"), money_out: april("40.00") },
    }),
    "GET /statistics/entries": ({ query }) =>
      query.get("row") === "not_filed_out"
        ? [entryOf(split, null, "40.00")]
        : split.purchases.map((each) => entryOf(split, each, each.amount)),
    "GET /reimbursements": () => [split],
    "DELETE /reimbursements/{reimbursement_id}/purchases/{purchase_id}": () => ({
      ...split,
      purchases: [BAKERY],
    }),
    "DELETE /reimbursements/{reimbursement_id}": () => undefined,
  });
  const panel = await open(user, row, figure);
  const [button] = await panel.findAllByRole("button", { name: "Purchases of Sam Example" });
  await user.click(button as HTMLElement);

  // When the split is changed there.
  const splitPanel = within(await screen.findByRole("dialog", { name: "Split a transfer" }));
  await user.click(await splitPanel.findByRole("button", { name: act.button }));
  if (act.confirm) {
    await user.click(await splitPanel.findByRole("button", { name: act.confirm }));
  }

  // Then the list has only what is there now.
  await waitFor(() => expect(panel.queryByText("Example Market")).toBeNull());
  await waitFor(() => expect(panel.queryAllByRole("row")).toHaveLength(listed.length ? 1 : 0));
  for (const text of listed) {
    panel.getByText(text);
  }
  expect(panel.queryAllByRole("combobox")).toHaveLength(listed.includes("Sam Example") ? 1 : 0);
});

// The figures of a page with one of every row, each with an amount of its own.
const EVERY_ROW: typeof STATISTICS = {
  ...STATISTICS,
  spending: {
    ...april("1.00"),
    groups: [
      {
        ...april("2.00"),
        group_id: "g1",
        name: "Home",
        categories: [{ ...april("3.00"), category_id: "c1", name: "Groceries" }],
      },
      { ...april("4.00"), group_id: null, name: null, categories: [] },
    ],
  },
  income: { ...april("5.00"), groups: [] },
  interest: april("6.00"),
  savings: { ...april("7.00"), groups: [] },
  not_filed: { money_in: april("8.00"), money_out: april("9.00") },
};
const HIDDEN = "00000000-0000-4000-8000-000000000001";
const YEAR = { first: "2026-01-01", last: "2026-12-31" };

it.each([
  { figure: "3.00", asked: { row: "category", category_id: "c1" } },
  { figure: "2.00", asked: { row: "group", kind: "spending", group_id: "g1" } },
  { figure: "4.00", asked: { row: "group", kind: "spending" } },
  { figure: "1.00", asked: { row: "kind", kind: "spending" } },
  { figure: "5.00", asked: { row: "kind", kind: "income" } },
  { figure: "6.00", asked: { row: "interest" } },
  { figure: "8.00", asked: { row: "not_filed_in" } },
  { figure: "9.00", asked: { row: "not_filed_out" } },
  { figure: "£3.00", asked: { row: "category", category_id: "c1" }, days: YEAR },
])("asks for what is behind $figure, with what is hidden", async ({ figure, asked, days }) => {
  // Given a page with something switched off.
  const { user, backend } = await start(`/statistics?hidden_category_id=${HIDDEN}`, {
    "GET /statistics": () => EVERY_ROW,
    "GET /statistics/entries": () => [SHOP],
  });
  const table = within(await screen.findByRole("table"));

  // When a figure is opened, then its row and its days are asked for.
  await user.click(table.getByRole("button", { name: figure }));
  const panel = within(await screen.findByRole("dialog"));
  await panel.findByText("Example Shop");
  const [call] = backend.sent("GET /statistics/entries");
  expect(Object.fromEntries(call?.query ?? [])).toEqual({
    first: "2026-04-01",
    last: "2026-04-30",
    ...days,
    ...asked,
    currency: "GBP",
    hidden_category_id: HIDDEN,
  });
  // And the panel says the figure it was opened with.
  panel.getByText(`${days ? "2026" : "April 2026"}: £${figure.replace("£", "")}`);
});
