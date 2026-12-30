// @vitest-environment jsdom

import { screen } from "@testing-library/react";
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
  draft_batch_id: "b1",
};

/** A payment of 20.50 is pending, so the two figures differ: only one is the answer. */
const DRAFT: Schemas["BatchResponse"] = {
  batch_id: "b1",
  account_id: "a1",
  status: "draft",
  created_at: "2026-12-30T10:00:00Z",
  filename: "statement.csv",
  balance: { booked: "120.50", available: "100.00" },
};

const RECORD: Schemas["ReconciliationResponse"] = {
  id: "r1",
  account_id: "a1",
  batch_id: "b1",
  computed_booked: "120.50",
  reported_booked: null,
  booked_difference: null,
  computed_available: "100.00",
  reported_available: "100.00",
  available_difference: "0.00",
  reconciled_through: null,
  confirmed_at: "2026-12-30T10:05:00Z",
};

it("confirms a Draft with the figure the User was shown", async () => {
  // Given a Draft open on its page.
  const { user, backend } = await startApp("/uploads/b1", {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [],
    "GET /accounts/aliases/names": () => [],
    "GET /institutions": () => [],
    "GET /uploads/{batch_id}": () => DRAFT,
    "GET /uploads/{batch_id}/transactions": () => [],
    "POST /uploads/{batch_id}/confirm": () => RECORD,
  });

  // When the User says that the banking app shows the same figure.
  await screen.findByRole("heading", { name: "Does your banking app show £100.00 now?" });
  await user.click(screen.getByRole("button", { name: "Yes, confirm" }));

  // Then they land on the Accounts, with a notice of what was recorded.
  expect(await screen.findByRole("heading", { name: "Accounts" })).toBeDefined();
  expect(screen.getByRole("alert").textContent).toContain("“Everyday” now holds £100.00.");

  // And that very figure was sent, for that Draft.
  const [confirmation, ...others] = backend.sent("POST /uploads/{batch_id}/confirm");
  expect(others).toEqual([]);
  expect(confirmation).toMatchObject({
    path: { batch_id: "b1" },
    body: { available_balance: "100.00" },
  });
});
