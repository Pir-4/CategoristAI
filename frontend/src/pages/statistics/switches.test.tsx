// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { startApp } from "../../testing/app";
import type { Routes } from "../../testing/backend";
import { ACCOUNT, COMPARISON, GROCERIES, STATISTICS } from "../../testing/fixtures";

// Ids as the backend makes them: the address is read for nothing else.
const id = (last: number) => `0197a5b0-0000-7000-8000-00000000000${last}`;

const HOME = { id: id(1), name: "Home", created_at: "2026-12-30T10:00:00Z" };
const FOOD = { ...GROCERIES, id: id(2), group_id: HOME.id };
const SALARY = { ...GROCERIES, id: id(3), name: "Salary", kind: "income" as const };
const RENT = { ...GROCERIES, id: id(4), name: "Rent", group_id: HOME.id };
const EVERYDAY = { ...ACCOUNT, id: id(5) };
const JOINT = { ...ACCOUNT, id: id(6), name: "Joint" };
const TRIPS = { ...ACCOUNT, id: id(7), name: "Trips", currency: "EUR" as const };

function start(address: string, routes: Routes = {}) {
  return startApp(address, {
    "GET /accounts": () => [EVERYDAY, JOINT, TRIPS],
    "GET /accounts/left-to-file": () => [
      { account_id: EVERYDAY.id, count: 2 },
      { account_id: JOINT.id, count: 1 },
    ],
    "GET /categories": () => [FOOD, RENT, SALARY],
    "GET /category-groups": () => [HOME],
    "GET /statistics/comparison": () => COMPARISON,
    "GET /statistics": () => STATISTICS,
    ...routes,
  });
}

type Backend = Awaited<ReturnType<typeof start>>["backend"];

/** What the last request for the figures left out. */
function hidden(backend: Backend) {
  const query = backend.sent("GET /statistics").at(-1)?.query;
  return {
    categories: query?.getAll("hidden_category_id"),
    accounts: query?.getAll("hidden_account_id"),
  };
}

function theSwitch(name: string) {
  return screen.getByRole<HTMLInputElement>("checkbox", { name });
}

/** The panel is open and has its switches. */
async function openPanel(user: Awaited<ReturnType<typeof start>>["user"]) {
  await user.click(await screen.findByRole("button", { name: "What to show" }));
  await screen.findByRole("checkbox", { name: "Home" });
}

it("asks for the figures without what is switched off, a whole group at once", async () => {
  // Given a group of two Categories, and an income one in none.
  let categories = [FOOD, RENT, SALARY];
  const { user, backend, reload } = await start("/statistics", {
    "GET /categories": () => categories,
  });
  await openPanel(user);
  // Offered are the Accounts in the currency shown.
  expect(theSwitch("Joint").checked).toBe(true);
  expect(screen.queryByRole("checkbox", { name: "Trips" })).toBeNull();

  // When one of the two is switched off, then the group says that some are on.
  await user.click(theSwitch("Rent"));
  await waitFor(() => expect(hidden(backend)).toEqual({ categories: [RENT.id], accounts: [] }));
  expect(theSwitch("Home").indeterminate).toBe(true);

  // When the group is clicked, it is all on, and clicked again all off.
  await user.click(theSwitch("Home"));
  await waitFor(() => expect(theSwitch("Rent").checked).toBe(true));
  expect(theSwitch("Home")).toMatchObject({ checked: true, indeterminate: false });
  await user.click(theSwitch("Home"));
  await waitFor(() =>
    expect(hidden(backend)).toEqual({ categories: [FOOD.id, RENT.id], accounts: [] }),
  );
  expect(theSwitch("Home")).toMatchObject({ checked: false, indeterminate: false });
  expect(theSwitch("Salary").checked).toBe(true);

  // Then a reload keeps that, and a Category added to the group since is shown.
  categories = [...categories, { ...RENT, id: id(8), name: "Repairs" }];
  await reload();
  await openPanel(user);
  expect(hidden(backend).categories).toEqual([FOOD.id, RENT.id]);
  expect(theSwitch("Repairs").checked).toBe(true);
  expect(theSwitch("Home").indeterminate).toBe(true);
});

it("says that something is hidden, until everything is shown again", async () => {
  // Given a page with nothing hidden, and two Accounts with something to file.
  const { user, backend } = await start("/statistics");
  await screen.findByRole("link", { name: "Joint (1)" });
  expect(screen.queryByText("Some categories or accounts are hidden")).toBeNull();

  // When an Account is switched off, then the page says so and leads to filing
  // only what it counts as not filed.
  await openPanel(user);
  await user.click(theSwitch("Joint"));
  await user.click(theSwitch("Salary"));
  await user.click(theSwitch("Rent"));
  await waitFor(() =>
    expect(hidden(backend)).toEqual({
      categories: [SALARY.id, RENT.id],
      accounts: [JOINT.id],
    }),
  );
  await user.keyboard("{Escape}");
  await screen.findByText("Some categories or accounts are hidden");
  const links = within(screen.getByRole("main")).getAllByRole("link", { name: /\(\d+\)$/ });
  expect(links.map((link) => link.textContent)).toEqual(["Everyday (2)"]);

  // When the User shows everything, then nothing is left out or said.
  await user.click(await screen.findByRole("button", { name: "Show everything" }));
  await waitFor(() => expect(hidden(backend)).toEqual({ categories: [], accounts: [] }));
  await screen.findByRole("link", { name: "Joint (1)" });
  expect(screen.queryByText("Some categories or accounts are hidden")).toBeNull();
  expect(window.location.search).toBe("");
});

it("keeps what is hidden when another period is opened, and when Back returns", async () => {
  // Given a year with a Category switched off, and months with others after them.
  const { user, backend } = await start("/statistics", {
    "GET /statistics": ({ query }) =>
      query.get("scale") === "month"
        ? { ...STATISTICS, period: { ...STATISTICS.period, scale: "month", next: "2026-05-02" } }
        : STATISTICS,
  });
  await openPanel(user);
  await user.click(theSwitch("Rent"));
  await user.keyboard("{Escape}");

  /** The period last asked for, still without the Category. */
  const asked = (scale: string, day: string | null) =>
    waitFor(() => {
      const query = backend.sent("GET /statistics").at(-1)?.query;
      expect([query?.get("scale"), query?.get("day")]).toEqual([scale, day]);
      expect(hidden(backend)).toEqual({ categories: [RENT.id], accounts: [] });
    });
  await asked("year", null);

  // When a month is opened, and the one after it, then it stays switched off.
  await user.click(await screen.findByRole("link", { name: "Apr" }));
  await asked("month", "2026-04-01");
  await user.click(await screen.findByRole("link", { name: "Next month" }));
  await asked("month", "2026-05-02");

  // And Back returns through the periods, the year still without it.
  window.history.back();
  await waitFor(() => expect(window.location.search).toContain("day=2026-04-01"));
  window.history.back();
  await waitFor(() => expect(window.location.search).toBe(`?hidden_category_id=${RENT.id}`));
});

it("takes an address that names nothing of the User's for one that hides nothing", async () => {
  // Given a cut-off id, and one of an Account that is not in the list.
  const { backend } = await start(
    `/statistics?hidden_category_id=0197a5b0&hidden_account_id=${id(9)}`,
  );
  await screen.findByRole("link", { name: "Joint (1)" });

  // Then only what the backend can read is sent, and nothing is called hidden.
  expect(hidden(backend)).toEqual({ categories: [], accounts: [id(9)] });
  expect(screen.queryByText("Some categories or accounts are hidden")).toBeNull();
});
