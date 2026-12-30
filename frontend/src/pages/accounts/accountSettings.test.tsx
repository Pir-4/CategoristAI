// @vitest-environment jsdom

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";
import { ACCOUNT } from "../../testing/fixtures";

const NOTHING_CHANGES: Schemas["AliasPreviewResponse"] = {
  to_internal: [],
  to_external: [],
  categorised: { total: 0, transfers: [] },
  in_reimbursement: { total: 0, transfers: [] },
  categorised_fingerprint: null,
};

/** The page of this Account, over a backend that keeps what is saved. */
function openAccount(account: Partial<Schemas["AccountResponse"]>, routes: Routes = {}) {
  let stored = { ...ACCOUNT, ...account };
  return startApp("/accounts/a1", {
    "GET /accounts": () => [stored],
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [],
    "GET /accounts/{account_id}/reconciliations": () => [],
    "GET /accounts/{account_id}/transactions": () => [],
    "GET /institutions": () => [],
    "GET /categories": () => [],
    "GET /category-groups": () => [],
    "GET /accounts/aliases/names": () => [],
    "POST /accounts/aliases/preview": () => NOTHING_CHANGES,
    "PATCH /accounts/{account_id}": ({ body }) => {
      const { name, aliases, filing_start } = body;
      stored = {
        ...stored,
        ...(name && { name }),
        ...(aliases && { aliases }),
        ...(filing_start !== undefined && { filing_start }),
      };
      return stored;
    },
    ...routes,
  });
}

const day = () => screen.findByLabelText<HTMLInputElement>("File transactions from");

it("sets the day an Account is filed from on its page, and takes it away", async () => {
  const { user, backend } = await openAccount({ aliases: ["Joint"] });

  // Nothing to save until it is changed.
  expect((await day()).value).toBe("");
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();

  fireEvent.change(await day(), { target: { value: "2027-01-01" } });
  await user.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
  expect((await day()).value).toBe("2027-01-01");

  await user.click(screen.getByRole("button", { name: "Clear the date" }));
  await user.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
  expect((await day()).value).toBe("");

  // The Aliases on the page may be old: they are not sent along.
  expect(backend.sent("PATCH /accounts/{account_id}").map((each) => each.body)).toEqual([
    { clear_categories: false, filing_start: "2027-01-01" },
    { clear_categories: false, filing_start: null },
  ]);
});

it("does not save half a date, which would take the day away", async () => {
  const { user, backend } = await openAccount({ filing_start: "2027-01-01" });
  const field = await day();
  // As a browser reports a date with its year deleted.
  Object.defineProperty(field, "validity", { value: { badInput: true } });
  fireEvent.change(field, { target: { value: "" } });

  await user.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByText("Enter the whole date, or clear it")).toBeDefined();
  expect(backend.sent("PATCH /accounts/{account_id}")).toEqual([]);
});

it("keeps the typed day and says why when it was not saved, until it is given up", async () => {
  const { user } = await openAccount(
    { filing_start: "2027-01-01" },
    { "PATCH /accounts/{account_id}": () => refusal(404, "account_not_found") },
  );
  fireEvent.change(await day(), { target: { value: "2027-02-01" } });
  await user.click(screen.getByRole("button", { name: "Save" }));

  await waitFor(async () => expect((await day()).getAttribute("aria-invalid")).toBe("true"));
  expect((await day()).value).toBe("2027-02-01");

  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect((await day()).value).toBe("2027-01-01");
  expect((await day()).getAttribute("aria-invalid")).not.toBe("true");
});

it("changes the Aliases on the page once their effect was agreed to", async () => {
  // Given a new Alias that would clear the Category of a transfer.
  const { user, backend } = await openAccount(
    { aliases: ["Joint"], filing_start: "2027-01-01" },
    {
      "POST /accounts/aliases/preview": () => ({
        ...NOTHING_CHANGES,
        to_internal: [{ name: "To Holiday", transfers: 1 }],
        categorised: {
          total: 1,
          transfers: [
            {
              id: "t1",
              account_id: "a2",
              reimbursement_id: null,
              merchant: "To Holiday",
              amount: "-5.00",
              currency: "GBP",
              completed_date: "2026-12-01T00:00:00",
              category_name: "Groceries",
            },
          ],
        },
        categorised_fingerprint: "f1",
      }),
    },
  );
  await user.click(await screen.findByRole("button", { name: "Edit aliases" }));
  await user.type(await screen.findByRole("combobox", { name: "Aliases" }), "Holiday{Enter}");

  // When it is saved without the agreement, then nothing is sent.
  const agree = await screen.findByRole("checkbox");
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(backend.sent("PATCH /accounts/{account_id}")).toEqual([]);

  // And when it is given, the page shows both names again.
  await user.click(agree);
  await user.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByRole("button", { name: "Edit aliases" });
  expect(screen.getByText("Holiday")).toBeDefined();
  expect(backend.sent("PATCH /accounts/{account_id}").map((each) => each.body)).toEqual([
    { aliases: ["Joint", "Holiday"], clear_categories: true, categorised_fingerprint: "f1" },
  ]);
});

it("renames an Account where its name stands", async () => {
  const { user, backend } = await openAccount({ name: "Everyday", aliases: ["Joint"] });
  await user.click(await screen.findByRole("button", { name: "Rename" }));
  const field = screen.getByRole("textbox", { name: "Name" });

  // An empty name is not sent.
  await user.clear(field);
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(screen.getByText("Enter a name")).toBeDefined();

  await user.type(field, "Daily{Enter}");
  expect(await screen.findByRole("heading", { name: "Daily" })).toBeDefined();
  expect(backend.sent("PATCH /accounts/{account_id}").map((each) => each.body)).toEqual([
    { clear_categories: false, name: "Daily" },
  ]);
});

it("keeps the typed name and says why when it was not saved", async () => {
  const { user } = await openAccount(
    {},
    { "PATCH /accounts/{account_id}": () => refusal(404, "account_not_found") },
  );
  await user.click(await screen.findByRole("button", { name: "Rename" }));
  const field = screen.getByRole<HTMLInputElement>("textbox", { name: "Name" });
  await user.type(field, " 2{Enter}");

  await waitFor(() => expect(field.getAttribute("aria-invalid")).toBe("true"));
  expect(field.value).toBe("Everyday 2");
});

// Sending the file is left to a browser: jsdom's `File` cannot be sent from here.
it("opens the upload of a statement for the Account whose page it is", async () => {
  const { user } = await openAccount({ name: "Everyday" });
  await user.click(await screen.findByRole("button", { name: "Upload statement" }));
  const window = await screen.findByRole("dialog", { name: "Upload statement" });
  expect(within(window).getByText("Everyday")).toBeDefined();
  expect(within(window).getByRole("button", { name: "Choose file" })).toBeDefined();
});

it.each([
  { which: "with a statement waiting", account: { draft_batch_id: "b1" } },
  { which: "that is closed", account: { is_active: false } },
])("offers no upload on an Account $which", async ({ account }) => {
  await openAccount(account);
  await screen.findByRole("button", { name: "Rename" });
  expect(screen.queryByRole("button", { name: "Upload statement" })).toBeNull();
});
