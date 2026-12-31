// @vitest-environment jsdom

import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { startApp } from "../../testing/app";
import { ACCOUNT, GROCERIES, STATISTICS } from "../../testing/fixtures";

type Statistics = typeof STATISTICS;

function start(statistics: Statistics) {
  return startApp("/statistics", {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/left-to-file": () => [{ account_id: "a1", count: 0 }],
    "GET /categories": () => [GROCERIES],
    "GET /category-groups": () => [],
    "GET /statistics": () => statistics,
  });
}

/** A Kind with one Category that has this much, in no group. */
function kind(name: string, amount: string): Statistics["spending"] {
  const line = { figures: STATISTICS.columns.map(() => null), total: amount };
  return {
    ...line,
    groups: [
      { ...line, group_id: null, name: null, categories: [{ ...line, category_id: name, name }] },
    ],
  };
}

/** What stands under the table's row headings, by their names. */
function rowNames() {
  return screen.getAllByRole("rowheader").map((cell) => cell.textContent);
}

it("says what is left of the income, and what of the savings came from earlier money", async () => {
  // Given more put aside than was left, and money still without a Category.
  await start({
    ...STATISTICS,
    income: { ...kind("Salary", "1000.00"), total: "1004.00" },
    interest: { figures: STATISTICS.columns.map(() => null), total: "4.00" },
    savings: kind("Broker", "990.00"),
    what_is_left: {
      net_income: "992.00",
      savings_rate: "0.125",
      from_earlier_money: "500.00",
      provisional: true,
    },
  });

  // Then each figure is under its name, and interest has a row of its own.
  expect((await screen.findByText("Savings rate")).nextSibling?.textContent).toBe("12.5%");
  expect(screen.getByText("Net income").nextSibling?.textContent).toBe("£992.00");
  expect(screen.getByText("Put into savings").nextSibling?.textContent).toBe("£990.00");
  expect(rowNames()).toEqual([
    "Salary",
    "Interest",
    "Total income",
    "Groceries",
    "Total spent",
    "Broker",
    "Total put into savings",
  ]);
  screen.getByText(/£500\.00 more than you had left/);
  screen.getByText("Provisional");
});

it("leaves out a rate, savings and marks there are none of", async () => {
  await start(STATISTICS);

  await screen.findByText("Net income");
  expect(screen.queryByText("Savings rate")).toBeNull();
  expect(screen.queryByText("Put into savings")).toBeNull();
  expect(screen.queryByText(/earlier money/)).toBeNull();
  expect(screen.queryByText("Provisional")).toBeNull();
  expect(rowNames()).toEqual(["Groceries", "Total spent"]);
});

it("says what was spent while the income is not known yet", async () => {
  // Given days past the statements, with money of spending alone.
  const unknown = { figures: STATISTICS.columns.map(() => null), total: null };
  await start({
    ...STATISTICS,
    income: { ...unknown, groups: [] },
    savings: { ...unknown, groups: [] },
    what_is_left: { ...STATISTICS.what_is_left, net_income: null },
  });

  expect((await screen.findByText("Spending")).nextSibling?.textContent).toBe("£12.00");
  expect(screen.queryByText("Income")).toBeNull();
  expect(screen.queryByText("Net income")).toBeNull();
});
