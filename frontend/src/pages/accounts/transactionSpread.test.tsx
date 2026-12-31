// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { ACCOUNT, GROCERIES, TRANSACTION } from "../../testing/fixtures";

/** Paid on the last day of October, before the Account is filed from. */
const RENT = {
  ...TRANSACTION,
  merchant: "Example Homes",
  start_date: "2026-10-31T09:00:00",
  category_id: "c1",
};

const YEAR = { months: 12, first_month: "2026-10-01" };

/** The Account page with this one payment, over a backend that keeps what it is sent. */
async function openAccount(payment: Schemas["TransactionResponse"]) {
  let stored = payment;
  const app = await startApp("/accounts/a1", {
    "GET /accounts": () => [{ ...ACCOUNT, filing_start: "2026-12-01" }],
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [],
    "GET /accounts/{account_id}/reconciliations": () => [],
    "GET /accounts/{account_id}/transactions": () => [stored],
    "GET /institutions": () => [],
    "GET /categories": () => [GROCERIES],
    "GET /category-groups": () => [],
    "PATCH /transactions/{transaction_id}": ({ body }) => {
      const { category_id = stored.category_id, spread = stored.spread } = body;
      stored = {
        ...stored,
        category_id,
        spread: category_id && spread && { first_month: "2026-10-01", ...spread },
      } as typeof stored;
      return stored;
    },
  });
  const row = within(await screen.findByRole("row", { name: /Example Homes/ }));
  const sent = () =>
    app.backend.sent("PATCH /transactions/{transaction_id}").map((each) => each.body);
  return { ...app, row, sent };
}

it("marks a payment as covering several months in its row, and takes it back", async () => {
  const { user, row, sent } = await openAccount(RENT);

  // When the User says how many, first more than there can be.
  await user.click(row.getByRole("button", { name: "Covers several months" }));
  const months = row.getByRole("textbox", { name: "How many months" });
  expect(document.activeElement).toBe(months);
  await user.clear(months);
  await user.keyboard("61{Enter}");

  // Then that is refused in words and not sent.
  expect(row.getByText("From 2 to 60 months")).toBeDefined();
  expect(sent()).toEqual([]);

  // When they correct it, then the month of payment is the first one, and the
  // row says which months those are, with the focus on the way to change them.
  await user.clear(months);
  await user.keyboard("12{Enter}");
  const change = await row.findByRole("button", { name: "Change months" });
  expect(sent()).toEqual([{ spread: YEAR }]);
  expect(row.getByText(/Covers Oct 2026 – Sept 2027/)).toBeDefined();
  expect(document.activeElement).toBe(change);

  // When they choose another first month, then that one is sent.
  await user.click(change);
  await user.selectOptions(row.getByRole("combobox", { name: "First month" }), "January 2027");
  await user.click(row.getByRole("button", { name: "Save" }));
  expect(await row.findByText(/Covers Jan – Dec 2027/)).toBeDefined();
  expect(sent()[1]).toEqual({ spread: { months: 12, first_month: "2027-01-01" } });

  // When they take it back, then the row offers it anew.
  await user.click(row.getByRole("button", { name: "Change months" }));
  await user.click(row.getByRole("button", { name: "Remove months" }));
  expect(await row.findByRole("button", { name: "Covers several months" })).toBeDefined();
  expect(row.queryByText(/Covers Jan/)).toBeNull();
  expect(sent()[2]).toEqual({ spread: null });
});

it("shows no months on a row whose Category was cleared", async () => {
  // Given a payment that covers a year.
  const { user, row } = await openAccount({ ...RENT, spread: YEAR });
  expect(row.getByText(/Covers Oct 2026/)).toBeDefined();
  const picker = row.getByRole<HTMLInputElement>("combobox", { name: /Category of/ });
  await waitFor(() => expect(picker.value).toBe("Groceries"));

  // When its Category is cleared, which takes the months with it.
  await user.click(picker);
  await user.click(await screen.findByRole("option", { name: "No category" }));

  // Then the row no longer says so.
  await waitFor(() => expect(row.queryByText(/Covers Oct 2026/)).toBeNull());
});

it("asks for a Category before a payment can cover several months", async () => {
  // Given a payment without one.
  const { user, row } = await openAccount({ ...RENT, category_id: null });

  // When the User says it covers several months, then they are told what it needs.
  await user.click(row.getByRole("button", { name: "Covers several months" }));
  expect(row.getByText(/Choose a category first/)).toBeDefined();
  expect(row.queryByRole("textbox", { name: "How many months" })).toBeNull();

  // And once they choose one, they can go on, from wherever they are by then.
  await user.click(row.getByRole("combobox", { name: /Category of/ }));
  await user.click(await screen.findByRole("option", { name: "Groceries" }));
  const months = await row.findByRole("textbox", { name: "How many months" });
  expect(document.activeElement).not.toBe(months);
});
