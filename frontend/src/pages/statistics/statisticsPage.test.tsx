// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { startApp } from "../../testing/app";
import type { Routes } from "../../testing/backend";
import { ACCOUNT, GROCERIES, STATISTICS, TRANSACTION } from "../../testing/fixtures";

const JOINT = { ...ACCOUNT, id: "a2", name: "Joint" };
const EUROS = { ...ACCOUNT, id: "a3", name: "Trips", currency: "EUR" as const };

/** Three Accounts, the first and the one in euros with something left to file. */
function start(address: string, routes: Routes = {}) {
  return startApp(address, {
    "GET /accounts": () => [ACCOUNT, JOINT, EUROS],
    "GET /accounts/left-to-file": () => [
      { account_id: "a1", count: 2 },
      { account_id: "a2", count: 0 },
      { account_id: "a3", count: 1 },
    ],
    "GET /accounts/balances": () => [],
    "GET /accounts/{account_id}/reconciliations": () => [],
    "GET /accounts/{account_id}/transactions": () => [TRANSACTION],
    "GET /transactions": () => [TRANSACTION],
    "GET /institutions": () => [],
    "GET /categories": () => [GROCERIES],
    "GET /category-groups": () => [],
    "GET /statistics": () => STATISTICS,
    ...routes,
  });
}

/** Statistics whose only Category has spent this much. */
function spent(amount: string): typeof STATISTICS {
  return { ...STATISTICS, spending: { figures: [amount], total: amount, groups: [] } };
}

/** An answer that waits until the test lets it go. */
function held() {
  let release = () => {};
  const until = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { until, release: () => release() };
}

function row(name: RegExp) {
  return screen.findByRole("row", { name });
}

it("keeps a month without data empty, and leads from money not filed to filing it", async () => {
  // Given a year filed from March, on a day in May, with a purchase not filed.
  const { user } = await start("/statistics", {
    "GET /statistics": () => ({
      ...STATISTICS,
      not_filed: {
        ...STATISTICS.not_filed,
        money_out: { ...STATISTICS.not_filed.money_out, total: "7.00" },
      },
    }),
  });

  // Then January to February and June on are empty, and March is a zero.
  const figures = within(await row(/^Groceries/)).getAllByRole("cell");
  expect(figures.map((cell) => cell.textContent)).toEqual(
    ["", "", "0.00", "12.00", "0.00"].concat(Array(7).fill(""), "£12.00"),
  );

  // And what is not filed has a row for the way it went, and only for that one.
  await row(/^Without a category, went out/);
  expect(screen.queryByRole("row", { name: /^Without a category, came in/ })).toBeNull();

  // When the User goes to file it, then the Account in this currency that has
  // some is offered, and opens on what is left there.
  const links = within(screen.getByRole("main")).getAllByRole("link", { name: /\(/ });
  expect(links.map((link) => link.textContent)).toEqual(["Everyday (2)"]);
  await user.click(links[0] as HTMLElement);
  await screen.findByRole("radio", { name: "Without a category: 2", checked: true });
});

it("tells a User with nothing filed what the page needs, and shows no table", async () => {
  await start("/statistics", {
    "GET /statistics": () => ({ ...STATISTICS, anything_filed: false }),
  });

  await screen.findByText("Nothing to show yet");
  expect(screen.queryByRole("table")).toBeNull();
});

it("asks for the currency chosen, over the old figures until it is answered", async () => {
  // Given Accounts in two currencies.
  const answer = held();
  const { user, backend, reload } = await start("/statistics", {
    "GET /statistics": async ({ query }) => {
      const currencies = ["GBP" as const, "EUR" as const];
      if (query.get("currency") !== "EUR") {
        return { ...spent("12.00"), currencies };
      }
      await answer.until;
      return { ...spent("3.00"), currency: "EUR", currencies };
    },
  });
  await screen.findByText("£12.00");

  // When the User chooses euros, then the pounds stay until the answer.
  await user.click(screen.getByRole("radio", { name: "EUR" }));
  await waitFor(() => expect(backend.sent("GET /statistics")).toHaveLength(2));
  expect(screen.getByText("£12.00")).toBeDefined();
  answer.release();
  await screen.findByText("€3.00");

  // And a reload keeps the choice.
  await reload();
  await screen.findByText("€3.00");
});

// Each way a write can reach the figures: through what is left to file, as
// everything done to Transactions, Accounts and splits does, through a
// Category, and through the order of the Accounts, which gives the currency.
it.each([
  {
    write: "a Transaction filed",
    page: "Accounts",
    act: async (user: Awaited<ReturnType<typeof start>>["user"]) => {
      await user.click(await screen.findByRole("link", { name: "Everyday" }));
      const picker = await screen.findByRole("combobox", { name: "Category of Example Shop" });
      await waitFor(() => expect((picker as HTMLInputElement).disabled).toBe(false));
      await user.click(picker);
      await user.keyboard("groc{Enter}");
    },
    address: "PATCH /transactions/{transaction_id}" as const,
  },
  {
    write: "a Category archived",
    page: "Categories",
    act: async (user: Awaited<ReturnType<typeof start>>["user"]) => {
      await user.click(await screen.findByRole("button", { name: "Actions for Groceries" }));
      await user.click(await screen.findByRole("menuitem", { name: "Archive" }));
      await user.click(
        within(await screen.findByRole("dialog")).getByRole("button", { name: "Archive" }),
      );
    },
    address: "PATCH /categories/{category_id}" as const,
  },
  {
    write: "an Account moved",
    page: "Accounts",
    act: async (user: Awaited<ReturnType<typeof start>>["user"]) => {
      await user.click(await screen.findByRole("button", { name: "Actions for Everyday" }));
      await user.click(await screen.findByRole("menuitem", { name: "Move down" }));
    },
    address: "PUT /accounts/{account_id}/place" as const,
  },
])("never shows the old figures after $write", async ({ page, act, address }) => {
  // Given the figures have been read once.
  const answer = held();
  let written = false;
  const { user, backend } = await start("/statistics", {
    "GET /statistics": async () => {
      if (!written) {
        return spent("12.00");
      }
      await answer.until;
      return spent("99.00");
    },
    "PATCH /transactions/{transaction_id}": () => {
      written = true;
      return { ...TRANSACTION, category_id: "c1", status: "categorized" };
    },
    "PATCH /categories/{category_id}": () => {
      written = true;
      return { ...GROCERIES, is_active: false };
    },
    "PUT /accounts/{account_id}/place": () => {
      written = true;
      return undefined;
    },
  });
  await screen.findByText("£12.00");

  // When something they are made of is changed on another page.
  await user.click(screen.getByRole("link", { name: page }));
  await act(user);
  await waitFor(() => expect(backend.sent(address)).toHaveLength(1));

  // Then coming back shows no figures until the new ones are there.
  await user.click(screen.getByRole("link", { name: "Statistics" }));
  await waitFor(() => expect(backend.sent("GET /statistics")).toHaveLength(2));
  expect(screen.queryByText("£12.00")).toBeNull();
  answer.release();
  await screen.findByText("£99.00");
});
