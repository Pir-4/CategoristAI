// @vitest-environment jsdom

import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";
import { ACCOUNT, TRANSACTION } from "../../testing/fixtures";

const PENDING: Schemas["TransactionResponse"] = {
  ...TRANSACTION,
  id: "p1",
  merchant: "Example Terminal",
  amount: "-20.00",
  bank_state: "pending",
};
const BOOKED: Schemas["TransactionResponse"] = {
  ...TRANSACTION,
  id: "t2",
  merchant: "Example Fuel",
  amount: "-18.50",
};

/** The page of a Draft that asks about one payment, and counts what it is told. */
function openDraft(routes: Routes = {}) {
  let answer: Schemas["AnswerMissingPayment"] = { answer: "still_pending", same_as_id: null };
  return startApp("/uploads/b1", {
    "GET /accounts": () => [{ ...ACCOUNT, draft_batch_id: "b1" }],
    "GET /accounts/aliases/names": () => [],
    "GET /uploads/{batch_id}": () => ({
      batch_id: "b1",
      account_id: "a1",
      status: "draft",
      created_at: "2026-12-30T10:00:00Z",
      balance: {
        booked: "71.50",
        available: answer.answer === "still_pending" ? "51.50" : "71.50",
      },
    }),
    "GET /uploads/{batch_id}/transactions": () => [
      { ...BOOKED, row_number: 3, was_pending: true, pending_merchant: "Old Label" },
    ],
    "GET /uploads/{batch_id}/missing-payments": () => [
      {
        transaction: PENDING,
        answer: answer.answer,
        same_as_id: answer.same_as_id ?? null,
        candidates: [BOOKED, TRANSACTION],
      },
    ],
    "PUT /uploads/{batch_id}/missing-payments/{transaction_id}": ({ body }) => {
      answer = body;
      return undefined;
    },
    ...routes,
  });
}

const radio = (name: RegExp) => screen.findByRole<HTMLInputElement>("radio", { name });

it("says which Transaction a missing payment is, and counts it once", async () => {
  // Given a Draft that counts a payment its statement does not have.
  const { user, backend } = await openDraft();
  await screen.findByRole("heading", { name: "Does your banking app show £51.50 now?" });
  expect(await screen.findByText(/was “Old Label”/)).toBeDefined();

  // When the User says it is another one, that alone is no answer yet.
  await user.click(await radio(/It is another transaction/));
  const sent = "PUT /uploads/{batch_id}/missing-payments/{transaction_id}";
  expect(backend.sent(sent)).toEqual([]);

  // Then the one they choose is sent, and the Balance is read again.
  await user.click(screen.getByRole("combobox", { name: "Which one" }));
  await user.click(await screen.findByRole("option", { name: /Example Fuel/ }));
  await screen.findByRole("heading", { name: "Does your banking app show £71.50 now?" });
  const [call, ...others] = backend.sent(sent);
  expect(others).toEqual([]);
  expect(call).toMatchObject({
    path: { batch_id: "b1", transaction_id: "p1" },
    body: { answer: "same_payment", same_as_id: "t2" },
  });
  expect((await radio(/It is another transaction/)).checked).toBe(true);
});

it("puts an answer back when it was not saved", async () => {
  const { user } = await openDraft({
    "PUT /uploads/{batch_id}/missing-payments/{transaction_id}": () =>
      refusal(404, "missing_payment_not_found"),
  });

  await user.click(await radio(/The bank cancelled it/));

  expect((await screen.findByRole("alert")).textContent).toContain("Could not save the answer");
  await waitFor(async () => expect((await radio(/Still pending/)).checked).toBe(true));
});

it("names the payment that is the whole of the difference with the banking app", async () => {
  // Given a User whose app shows another figure.
  const { user } = await openDraft();
  await user.click(await screen.findByRole("button", { name: "No, another figure" }));
  const figure = screen.getByRole("textbox", { name: /Balance in the banking app/ });
  const hint = /exactly the pending payment “Example Terminal”/;

  // When the difference is not the payment's amount, nothing is claimed.
  fireEvent.change(figure, { target: { value: "70.00" } });
  expect(screen.queryByText(hint)).toBeNull();

  // When it is, the payment is named.
  fireEvent.change(figure, { target: { value: "71.50" } });
  expect(await screen.findByText(hint)).toBeDefined();

  // And once it is answered, no difference is its doing, however large.
  await user.click(await radio(/The bank cancelled it/));
  await waitFor(() => expect(screen.queryByText(hint)).toBeNull());
  fireEvent.change(figure, { target: { value: "91.50" } });
  expect(screen.getByText(/^.£20\.00$/)).toBeDefined();
  expect(screen.queryByText(hint)).toBeNull();
});
