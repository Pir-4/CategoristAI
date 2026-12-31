// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import type { Routes } from "../../testing/backend";
import { ACCOUNT, COMPARISON, GROCERIES, STATISTICS, TRANSACTION } from "../../testing/fixtures";

/** What falls in April of a payment for a year, made in January. */
const RENT: Schemas["StatisticsEntryResponse"] = {
  kind: "part",
  day: "2026-04-30",
  amount: "12.00",
  whole: "144.00",
  transaction: {
    ...TRANSACTION,
    merchant: "Example Homes",
    amount: "-144.00",
    start_date: "2026-01-10T09:15:00",
    category_id: "c1",
    spread: { months: 12, first_month: "2026-01-01" },
  },
  purchase: null,
};

function start(address: string, routes: Routes = {}) {
  return startApp(address, {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/left-to-file": () => [{ account_id: "a1", count: 0 }],
    "GET /categories": () => [GROCERIES],
    "GET /category-groups": () => [],
    "GET /statistics": () => STATISTICS,
    "GET /statistics/comparison": () => COMPARISON,
    "GET /statistics/entries": () => [RENT],
    ...routes,
  });
}

const choice = (name: string) => screen.findByRole<HTMLInputElement>("radio", { name });

/** The row of the figures, which the comparison has a namesake of. */
async function groceries() {
  const table = await screen.findByRole("table", { name: /^Income, spending and savings/ });
  return within(within(table).getByRole("row", { name: /^Groceries/ }));
}

it("asks for every part of the page as paid, or spread once that is chosen", async () => {
  // Given a month.
  const { user, backend, reload } = await start("/statistics?scale=month");
  const asked = () =>
    (["GET /statistics", "GET /statistics/comparison"] as const).map((read) =>
      backend.sent(read).at(-1)?.query.get("spread"),
    );

  // When it is opened, then it is read as paid.
  expect((await choice("As paid")).checked).toBe(true);
  await waitFor(() => expect(asked()).toEqual([null, null]));

  // When the User chooses "spread", then the figures and the comparison are.
  await user.click(await choice("Spread"));
  await waitFor(() => expect(asked()).toEqual(["true", "true"]));

  // And a reload keeps it, and what is behind a figure is asked for likewise.
  await reload();
  const row = await groceries();
  expect((await choice("Spread")).checked).toBe(true);
  await user.click(row.getByRole("button", { name: "12.00" }));
  await screen.findByText("Example Homes");
  expect(backend.sent("GET /statistics/entries").at(-1)?.query.get("spread")).toBe("true");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  // When they go back to "as paid", then the address is as it was.
  await user.click(await choice("As paid"));
  await waitFor(() => expect(asked()).toEqual([null, null]));
  expect(window.location.search).toBe("?scale=month");
});

it("says which payment a part is of, and changes its Category there", async () => {
  // Given a figure with a part of a payment.
  const { user, backend } = await start("/statistics?spread=true", {
    "PATCH /transactions/{transaction_id}": () => ({
      ...RENT.transaction,
      category_id: null,
      spread: null,
    }),
  });

  // When it is opened, then the part is told from the whole.
  await user.click((await groceries()).getByRole("button", { name: "12.00" }));
  const panel = within(await screen.findByRole("dialog"));
  await panel.findByText("Example Homes");
  panel.getByText(/10 Jan 2026/);
  panel.getByText("£12.00");
  panel.getByText(/^Part of £144\.00.*Jan.*Dec 2026/);

  // When its Category is taken away, then the payment loses it, and with it
  // the months it covered.
  const picker = panel.getByRole<HTMLInputElement>("combobox", {
    name: "Category of Example Homes",
  });
  await waitFor(() => expect(picker.value).toBe("Groceries"));
  await user.click(picker);
  await user.click(await screen.findByRole("option", { name: "No category" }));
  await panel.findByText("Part of £144.00");
  expect(backend.sent("PATCH /transactions/{transaction_id}").map((each) => each.body)).toEqual([
    { category_id: null },
  ]);
});

it("offers the choice while there is nothing to show as paid", async () => {
  // Given a User whose only payment was made before the Filing Start.
  const { user } = await start("/statistics", {
    "GET /statistics": ({ query }) => ({
      ...STATISTICS,
      anything_filed: query.get("spread") === "true",
    }),
  });
  await screen.findByText("Nothing to show yet");

  // When they choose "spread", then what it covers is there.
  await user.click(await choice("Spread"));
  await groceries();
});
