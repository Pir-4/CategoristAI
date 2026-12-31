// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";
import { ACCOUNT, COMPARISON, GROCERIES, STATISTICS } from "../../testing/fixtures";

const MONTH: typeof STATISTICS = {
  ...STATISTICS,
  period: { ...STATISTICS.period, scale: "month", first: "2026-05-01", last: "2026-05-31" },
};
const RENT = "0197a5b0-0000-7000-8000-000000000004";
const JOINT = { account_id: "a2", name: "Joint" };

function start(address: string, routes: Routes = {}) {
  return startApp(address, {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/left-to-file": () => [],
    "GET /categories": () => [GROCERIES],
    "GET /category-groups": () => [],
    "GET /statistics": ({ query }) => (query.get("scale") === "month" ? MONTH : STATISTICS),
    "GET /statistics/comparison": () => COMPARISON,
    ...routes,
  });
}

function section() {
  return screen.findByRole("region", { name: "What differs from usual" });
}

it("compares a month alone, with the choices of the page", async () => {
  // Given a year, which is compared with nothing.
  const { user, backend } = await start(`/statistics?currency=GBP&hidden_category_id=${RENT}`);
  const april = await screen.findByRole("link", { name: "Apr" });
  expect(backend.sent("GET /statistics/comparison")).toEqual([]);

  // When a month of it is opened, then what is asked for is that month, as shown.
  await user.click(april);
  await section();
  await waitFor(() => expect(backend.sent("GET /statistics/comparison")).toHaveLength(1));
  expect(Object.fromEntries(backend.sent("GET /statistics/comparison")[0]?.query ?? [])).toEqual({
    day: "2026-04-01",
    currency: "GBP",
    hidden_category_id: RENT,
  });
});

it("says how far the data goes, what the month is compared to and which months are left out", async () => {
  // Given an Account behind, and two months left out for one reason and one for another.
  const month = (first: string, last: string) => ({ first, last, accounts: [JOINT] });
  await start("/statistics?scale=month", {
    "GET /statistics": () => ({
      ...MONTH,
      data_through: { day: "2026-05-14", behind: [JOINT] },
    }),
    "GET /statistics/comparison": () => ({
      ...COMPARISON,
      left_out: [
        { ...month("2026-01-01", "2026-01-31"), reason: "filed_from_later" },
        { ...month("2026-02-01", "2026-02-28"), reason: "filed_from_later" },
        { ...month("2026-03-01", "2026-03-31"), reason: "not_filed" },
      ],
    }),
  });

  // Then the page says each of them, a reason once.
  await screen.findByText(/^Data through 14 May 2026\..*: Joint\.$/);
  const inside = within(await section());
  await inside.findByText(/^May 2026 is compared with April 2026\..*full so far: 2\./);
  inside.getByRole("columnheader", { name: "Previous month" });
  inside.getByText(/Only 1\s?–\s?14 May 2026 is counted/);
  expect(inside.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "January 2026, February 2026 — filed only from a later day: Joint",
    "March 2026 — some transactions have no category: Joint",
  ]);
});

it.each([
  {
    how: "less, by the day the data goes through",
    comparison: COMPARISON,
    words: "By 14 May 2026 you had spent £7.00 less than by the same day of the previous month.",
    beside: "April 2026",
  },
  {
    how: "more, over a whole month",
    comparison: {
      ...COMPARISON,
      compared_to: "typical_month",
      through: "2026-05-31",
      spending: { amount: "12.50", usual: "12.00", difference: "0.50" },
    } satisfies typeof COMPARISON,
    words: "Over the whole month you spent £0.50 more than in a typical month.",
    beside: "Usual",
  },
  {
    how: "as much",
    comparison: {
      ...COMPARISON,
      spending: { amount: "12.00", usual: "12.00", difference: "0.00" },
    },
    words: "By 14 May 2026 you had spent as much as by the same day of the previous month.",
    beside: "April 2026",
  },
])("says whether the month goes faster than usual: $how", async ({ comparison, words, beside }) => {
  await start("/statistics?scale=month", { "GET /statistics/comparison": () => comparison });

  const inside = within(await section());
  await inside.findByText(words);
  const lines = inside.getByRole("group", { name: "Lines" });
  expect(Array.from(lines.children, (line) => line.textContent)).toEqual(["May 2026", beside]);
});

it("has the days of the chart in a table, folded until it is asked for", async () => {
  // Given a month in progress beside the previous one.
  const { user } = await start("/statistics?scale=month", {
    "GET /statistics/comparison": () => ({
      ...COMPARISON,
      pace: [
        { day: "2026-05-01", spent: "0.00", usual: "3.00" },
        { day: "2026-05-02", spent: "5.00", usual: "12.00" },
      ],
    }),
  });
  const inside = within(await section());
  const fold = await inside.findByRole("button", { name: /day by day, in figures$/ });
  expect(fold.getAttribute("aria-expanded")).toBe("false");

  // When it is opened, then each day has both figures.
  await user.click(fold);
  const table = await inside.findByRole("table", { name: /^Spending from the start/ });
  expect(
    within(table)
      .getAllByRole("row")
      .map((row) => Array.from(row.children, (cell) => cell.textContent)),
  ).toEqual([
    ["Day", "May 2026", "April 2026"],
    ["1 May 2026", "£0.00", "£3.00"],
    ["2 May 2026", "£5.00", "£12.00"],
  ]);
});

it.each([
  { how: "the days it covers so far", through: "2026-05-14", name: /^1\s?–\s?14 May$/ },
  { how: "the month once it is whole", through: "2026-05-31", name: "May 2026" },
])("names the figures of the month by $how", async ({ through, name }) => {
  await start("/statistics?scale=month", {
    "GET /statistics/comparison": () => ({ ...COMPARISON, through }),
  });

  await within(await section()).findByRole("columnheader", { name });
});

it.each([
  { waits: true, words: /^The statements do not reach/ },
  { waits: false, words: /It takes a whole month before it/ },
])("says why there is nothing to compare with", async ({ waits, words }) => {
  await start("/statistics?scale=month", {
    "GET /statistics/comparison": () => ({
      ...COMPARISON,
      compared_to: "nothing",
      waits_for_data: waits,
      compared_with: [],
      through: null,
      spending: null,
      pace: [],
      changes: [],
    }),
  });

  await within(await section()).findByText(words);
});

it("keeps the rest of the page when the comparison cannot be read", async () => {
  let isDown = true;
  const { user } = await start("/statistics?scale=month", {
    "GET /statistics/comparison": () => (isDown ? refusal(422, "internal_error") : COMPARISON),
  });

  // Then the section says so, over the table.
  const inside = within(await section());
  await inside.findByText("Could not compare this month with the others");
  screen.getByRole("table", { name: /^Income, spending and savings/ });

  // When it can be again, then it is shown.
  isDown = false;
  await user.click(inside.getByRole("button", { name: "Try again" }));
  await inside.findByRole("row", { name: /^Groceries.*-£7\.00$/ });
  expect(inside.queryByText("Could not compare this month with the others")).toBeNull();
});
