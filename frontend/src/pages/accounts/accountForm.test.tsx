// @vitest-environment jsdom

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";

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

it("sends the opening balance as the User's bank writes it", async () => {
  // Given a User adding an Account they had before the app.
  const { user, backend } = await startApp("/accounts", {
    "GET /accounts": () => [],
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [],
    "GET /accounts/aliases/names": () => [],
    "GET /institutions": () => [
      {
        institution: "revolut",
        name: "Revolut",
        products: [{ name: "Current", alias_pattern: null }],
        currencies: ["GBP"],
      },
    ],
    "POST /accounts": () => ACCOUNT,
  });
  await user.click(
    (await screen.findAllByRole("button", { name: "Add account" }))[0] as HTMLElement,
  );
  const panel = within(await screen.findByRole("dialog", { name: "Add account" }));
  await user.type(panel.getByRole("textbox", { name: "Name" }), "Everyday");
  for (const [field, option] of [
    ["Bank", "Revolut"],
    ["Product", "Current"],
    ["Currency", "GBP"],
  ] as const) {
    await user.click(panel.getByRole("combobox", { name: field }));
    await user.click(await screen.findByRole("option", { name: option }));
  }
  await user.click(panel.getByRole("switch"));

  // When they set what it held in one go, with a comma for a point.
  fireEvent.change(panel.getByRole("textbox", { name: "Opening balance" }), {
    target: { value: "1 279,21" },
  });
  await user.type(panel.getByLabelText(/^Opening balance date/), "2026-12-01");
  await user.click(panel.getByRole("button", { name: "Add account" }));

  // Then that very amount is sent.
  await waitFor(() =>
    expect(backend.sent("POST /accounts").map((each) => each.body)).toMatchObject([
      { opening_balance: "1279.21", opening_balance_date: "2026-12-01" },
    ]),
  );
});
