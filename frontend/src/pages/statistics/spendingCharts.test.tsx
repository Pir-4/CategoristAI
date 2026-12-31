// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { startApp } from "../../testing/app";
import type { Routes } from "../../testing/backend";
import { ACCOUNT, GROCERIES, STATISTICS } from "../../testing/fixtures";

// Ids as the backend makes them: the address is read for nothing else.
const id = (last: number) => `0197a5b0-0000-7000-8000-00000000000${last}`;

const HOME = { id: id(1), name: "Home", created_at: "2026-12-30T10:00:00Z" };
const FUN = { ...HOME, id: id(2), name: "Fun" };
const RENT = { ...GROCERIES, id: id(3), name: "Rent", group_id: HOME.id };
const FOOD = { ...GROCERIES, id: id(4), name: "Food", group_id: HOME.id };
const CLOTHES = { ...GROCERIES, id: id(5), name: "Clothes", group_id: FUN.id };
const BOOKS = { ...GROCERIES, id: id(6), name: "Books", group_id: FUN.id };

/** April, the one month of the year with anything in it. */
const line = (april: string) => ({
  figures: STATISTICS.columns.map((_, month) => (month === 3 ? april : null)),
  total: april,
});
const category = ({ id: category_id, name }: typeof RENT, april: string) => ({
  ...line(april),
  category_id,
  name,
});

/** Two groups, and in Fun more brought back than bought of one Category. */
const SPENT: typeof STATISTICS = {
  ...STATISTICS,
  spending: {
    ...line("930.00"),
    groups: [
      {
        ...line("900.00"),
        group_id: HOME.id,
        name: HOME.name,
        categories: [category(RENT, "700.00"), category(FOOD, "200.00")],
      },
      {
        ...line("30.00"),
        group_id: FUN.id,
        name: FUN.name,
        categories: [category(CLOTHES, "-20.00"), category(BOOKS, "50.00")],
      },
    ],
  },
};

function start(address: string, routes: Routes = {}) {
  return startApp(address, {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/left-to-file": () => [],
    "GET /categories": () => [RENT, FOOD, CLOTHES, BOOKS],
    "GET /category-groups": () => [HOME, FUN],
    "GET /statistics": () => SPENT,
    ...routes,
  });
}

/** What the charts are made of, by their legend. */
async function parts() {
  const legend = await screen.findByRole("group", { name: "Colours" });
  return Array.from(legend.children, (part) => part.textContent);
}

afterEach(() => {
  vi.doUnmock("./charts");
  vi.restoreAllMocks();
});

it("shows the Categories of a group that is clicked, until Back, and every one when asked", async () => {
  // Given charts by group.
  const { user, backend, reload } = await start("/statistics");
  expect(await parts()).toEqual(["Home", "Fun"]);

  // When one is opened, then they show what is inside it.
  await user.click(screen.getByRole("link", { name: "Fun" }));
  await waitFor(async () => expect(await parts()).toEqual(["Clothes", "Books"]));
  // The link that was clicked is gone: the focus is on what took its place.
  const heading = await screen.findByRole("heading", { name: "What spending is made of: Fun" });
  expect(document.activeElement).toBe(heading);

  // And Back returns to the groups.
  window.history.back();
  await waitFor(async () => expect(await parts()).toEqual(["Home", "Fun"]));

  // When every Category is asked for, then a reload keeps that.
  await user.click(screen.getByRole("radio", { name: "Categories" }));
  await waitFor(async () => expect(await parts()).toEqual(["Rent", "Food", "Clothes", "Books"]));
  await reload();
  expect(await parts()).toEqual(["Rent", "Food", "Clothes", "Books"]);

  // And none of it asked the backend for figures it had given.
  expect(backend.sent("GET /statistics")).toHaveLength(2);
});

it("names a Category refunded more than spent instead of drawing it in the ring", async () => {
  await start("/statistics?parts=categories");

  const named = await screen.findByText(/^More was refunded than spent/);
  expect(named.textContent).toContain("Clothes (-£20.00)");
  expect(named.textContent).not.toContain("Books");
});

it("keeps the figures on the page when the charts cannot be loaded", async () => {
  // Given a library that does not come, as when the app was deployed anew.
  vi.doMock("./charts", () => {
    throw new Error("Failed to fetch dynamically imported module");
  });
  // React reports what a boundary caught; that is not this test's to show.
  vi.spyOn(console, "error").mockImplementation(() => {});
  await start("/statistics");

  await screen.findByText("Could not show the charts");
  expect(within(screen.getByRole("table")).getByText("£930.00")).toBeDefined();
});
