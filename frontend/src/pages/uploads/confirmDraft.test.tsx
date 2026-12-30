// @vitest-environment jsdom

import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";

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

/** The app over a backend that holds one Draft and takes its confirmation. */
function start(address: string, routes: Routes = {}) {
  return startApp(address, {
    "GET /accounts": () => [ACCOUNT],
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [],
    "GET /accounts/aliases/names": () => [],
    "GET /institutions": () => [],
    "GET /uploads/{batch_id}": () => DRAFT,
    "GET /uploads/{batch_id}/transactions": () => [],
    "POST /uploads/{batch_id}/confirm": () => RECORD,
    ...routes,
  });
}

it("confirms a Draft with the figure the User was shown", async () => {
  // Given a Draft open on its page, in an Account with nothing left to file.
  const { user, backend } = await start("/uploads/b1");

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

it("tells what was recorded and leads to what the Account has left to file", async () => {
  // Given a Draft whose Available Balance is not what the banking app shows.
  const { user, backend } = await start("/uploads/b1", {
    "POST /uploads/{batch_id}/confirm": () => ({
      ...RECORD,
      reported_available: "90.50",
      available_difference: "9.50",
    }),
    "GET /accounts/left-to-file": () => [
      { account_id: "a2", count: 7 },
      { account_id: "a1", count: 3 },
    ],
    "GET /accounts/{account_id}/transactions": () => [],
    "GET /transactions": () => [],
    "GET /categories": () => [],
    "GET /category-groups": () => [],
  });

  // When the User confirms it with their own figure, set in one go.
  await user.click(await screen.findByRole("button", { name: "No, another figure" }));
  const figure = screen.getByRole("textbox", { name: /Balance in the banking app/ });
  fireEvent.change(figure, { target: { value: "90,50" } });
  await user.click(screen.getByRole("button", { name: "Confirm with this figure" }));

  // Then they are asked about this Account's Transactions, the difference told beside it.
  await screen.findByRole("heading", { name: /without a category in “Everyday”: 3$/ });
  expect(screen.getByRole("alert").textContent).toMatch(
    /now holds £100\.00\..*recorded: \+?£9\.50/,
  );
  expect(backend.sent("POST /uploads/{batch_id}/confirm").map((each) => each.body)).toEqual([
    { available_balance: "90.50" },
  ]);

  // When they choose to file now, then the Account is open on what is left.
  await user.click(screen.getByRole("button", { name: "File now" }));
  const left = await screen.findByRole<HTMLInputElement>("radio", { name: /Without a category/ });
  expect(left.checked).toBe(true);
});

it.each([
  { before: "known", answered: true },
  { before: "still on its way", answered: false },
])(
  "asks with a number read after the confirmation, the earlier one $before",
  async ({ answered }) => {
    // Given a User who comes from the Accounts, where nothing was left to file,
    // and a backend that is slow to count.
    const answers: ((count: number) => void)[] = [];
    const { user } = await start("/accounts", {
      "GET /accounts/left-to-file": () =>
        new Promise((resolve) => {
          answers.push((count) => resolve([{ account_id: "a1", count }]));
        }),
    });
    const [openDraft] = await screen.findAllByRole("link", { name: "Open draft" });
    await waitFor(() => expect(answers).toHaveLength(1));
    if (answered) {
      answers[0]?.(0);
    }

    // When they confirm the Draft.
    await user.click(openDraft as HTMLElement);
    await user.click(await screen.findByRole("button", { name: "Yes, confirm" }));

    // Then it is reported as saved before anything is counted.
    expect((await screen.findByRole("alert")).textContent).toContain("Statement confirmed");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "File now" }).disabled).toBe(true);

    // And the question has the new number, not the earlier one.
    answers[0]?.(0);
    await waitFor(() => expect(answers).toHaveLength(2));
    answers[1]?.(3);
    await screen.findByRole("heading", { name: /: 3$/ });

    // When they leave it for later, then the Accounts show the number.
    await user.click(screen.getByRole("button", { name: "Later" }));
    await waitFor(() => expect(answers).toHaveLength(3));
    answers[2]?.(3);
    expect(await screen.findByRole("link", { name: "Without a category: 3" })).toBeDefined();
  },
);

it("reports the statement as saved when what is left to file cannot be counted", async () => {
  const { user } = await start("/uploads/b1", {
    "GET /accounts/left-to-file": () => refusal(404, "http_error"),
  });

  await user.click(await screen.findByRole("button", { name: "Yes, confirm" }));

  expect(await screen.findByRole("heading", { name: "Accounts" })).toBeDefined();
  expect(screen.getByText("Statement confirmed")).toBeDefined();
  expect(screen.getByText(/“Everyday” now holds £100\.00\./)).toBeDefined();
});
