// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { startApp } from "../../testing/app";
import { COMPARISON, STATISTICS } from "../../testing/fixtures";

const LINE = { figures: ["7.00", "5.00"], total: "12.00" };

/**
 * A month by two weeks. Its days are no calendar's: whatever the page asks for
 * next, it can only have from the answer.
 */
const MONTH: typeof STATISTICS = {
  ...STATISTICS,
  period: {
    scale: "month",
    first: "2026-04-01",
    last: "2026-04-30",
    previous: "2026-03-17",
    next: "2026-05-02",
  },
  columns: [
    { first: "2026-04-01", last: "2026-04-05", has_data: true },
    { first: "2026-04-06", last: "2026-04-12", has_data: true },
  ],
  spending: { ...LINE, groups: [] },
  not_filed: { money_in: LINE, money_out: LINE },
};

const WEEK: typeof STATISTICS = {
  ...MONTH,
  period: { ...MONTH.period, scale: "week", first: "2026-04-06", last: "2026-04-12" },
};

afterEach(() => vi.restoreAllMocks());

/** The current year, or a month and a week with others on both sides. */
async function start(address: string) {
  const app = await startApp(address, {
    "GET /accounts": () => [],
    "GET /accounts/left-to-file": () => [],
    "GET /accounts/balances": () => [],
    "GET /institutions": () => [],
    "GET /categories": () => [],
    "GET /category-groups": () => [],
    "GET /statistics/comparison": () => COMPARISON,
    "GET /statistics": ({ query }) =>
      ({ year: STATISTICS, month: MONTH, week: WEEK })[query.get("scale") ?? "year"] ?? STATISTICS,
  });
  return {
    ...app,
    /** What the last request asked for. */
    asked: async (query: Record<string, string>) => {
      await waitFor(() =>
        expect(Object.fromEntries(app.backend.sent("GET /statistics").at(-1)?.query ?? [])).toEqual(
          query,
        ),
      );
    },
  };
}

// Spaces around the dash of a range come and go with the version of the browser.
const THE_WEEK = /^6\s?–\s?12 Apr 2026$/;

/** The table of the figures: a month has one of what differs, too. */
function theTable() {
  return screen.getByRole("table", { name: /^Income, spending and savings/ });
}

function headings() {
  return within(theTable())
    .getAllByRole("columnheader")
    .slice(1, -1)
    .map((heading) => heading.textContent?.replace(/\s–\s/, "–"));
}

it("opens a month from the year and a week from the month, and Back returns", async () => {
  // Given the year, filed from March, on a day in May.
  const { user, asked, reload } = await start("/statistics?currency=GBP");
  await screen.findByRole("heading", { name: "2026" });

  // Then only the months with something in them open.
  const table = theTable();
  const months = within(table).getAllByRole("link");
  expect(months.map((month) => month.textContent)).toEqual(["Mar", "Apr", "May"]);

  // When April is opened, then it is by weeks, and a week of it by days.
  await user.click(within(table).getByRole("link", { name: "Apr" }));
  await screen.findByRole("heading", { name: "April 2026" });
  await asked({ scale: "month", day: "2026-04-01", currency: "GBP" });
  expect(headings()).toEqual(["1–5", "6–12"]);
  await user.click(screen.getByRole("link", { name: /^6\s?–\s?12$/ }));
  await screen.findByRole("heading", { name: THE_WEEK });
  await asked({ scale: "week", day: "2026-04-06", currency: "GBP" });
  // A day opens nothing.
  expect(headings()).toEqual(["Wed 1", "Mon 6"]);
  expect(within(theTable()).queryAllByRole("link")).toEqual([]);

  // And a reload keeps the week, and Back returns to the month and the year.
  await reload();
  await screen.findByRole("heading", { name: THE_WEEK });
  window.history.back();
  await screen.findByRole("heading", { name: "April 2026" });
  window.history.back();
  await screen.findByRole("heading", { name: "2026" });
});

it("opens a period on its last column with data, and leaves it there after a switch", async () => {
  // Given columns of 100 each, and room for the name and two and a half of them.
  vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return this instanceof HTMLTableCellElement ? this.cellIndex * 100 : 0;
  });
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(100);
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(350);
  const { user, asked } = await start("/statistics");
  await screen.findByRole("heading", { name: "2026" });
  const box = () => theTable().parentElement?.parentElement as HTMLElement;

  // Then the year is open on April and May, and the names cover no part of April.
  expect(box().scrollLeft).toBe(300);

  // When the User scrolls back and chooses "spread", then it stays.
  box().scrollLeft = 40;
  await user.click(screen.getByRole("radio", { name: "Spread" }));
  await asked({ scale: "year", spread: "true" });
  await waitFor(() => expect(theTable().closest("[aria-busy=true]")).toBeNull());
  expect(box().scrollLeft).toBe(40);

  // When a month is opened, then it begins anew: both its weeks fit.
  await user.click(within(theTable()).getByRole("link", { name: "Apr" }));
  await screen.findByRole("heading", { name: "April 2026" });
  expect(box().scrollLeft).toBe(0);
});

it("turns to the days the backend named, and back to the current period", async () => {
  const { user, asked } = await start("/statistics?scale=month&day=2026-04-09");

  await user.click(await screen.findByRole("link", { name: "Next month" }));
  await asked({ scale: "month", day: "2026-05-02" });
  await user.click(screen.getByRole("link", { name: "Previous month" }));
  await asked({ scale: "month", day: "2026-03-17" });
  // Each is a step.
  window.history.back();
  await waitFor(() => expect(window.location.search).toBe("?scale=month&day=2026-05-02"));

  // When the User returns, then no day is asked for: the backend knows which it is.
  await user.click(screen.getByRole("link", { name: "This month" }));
  await asked({ scale: "month" });
});

it("shows the current period for a day of a year nobody means", async () => {
  // Given an address with a slip in the year, which the backend would refuse.
  const { asked } = await start("/statistics?scale=month&day=0001-01-05");

  await screen.findByRole("heading", { name: "April 2026" });
  await asked({ scale: "month" });
});

it("turns no further than the backend says, and offers no way back to where it is", async () => {
  // Given the current year, with nothing before it.
  const { user, backend } = await start("/statistics?scale=year");
  await screen.findByRole("heading", { name: "2026" });
  expect(screen.queryByRole("link", { name: "This year" })).toBeNull();

  for (const name of ["Previous year", "Next year"]) {
    await user.click(screen.getByRole("link", { name }));
  }
  expect(window.location.search).toBe("?scale=year");
  expect(backend.sent("GET /statistics")).toHaveLength(1);
});

it("changes the scale around the same day, and Back leaves the page", async () => {
  // Given a month reached from another page.
  const { user, asked } = await start("/accounts");
  await user.click(await screen.findByRole("link", { name: "Statistics" }));
  await user.click(await screen.findByRole("link", { name: "Apr" }));
  await screen.findByRole("heading", { name: "April 2026" });

  // When the User asks for the week.
  await user.click(screen.getByRole("radio", { name: "Week" }));
  await asked({ scale: "week", day: "2026-04-01" });

  // Then Back is not the month again, but where it was opened from.
  await screen.findByRole("heading", { name: THE_WEEK });
  window.history.back();
  await screen.findByRole("heading", { name: "2026" });
});
