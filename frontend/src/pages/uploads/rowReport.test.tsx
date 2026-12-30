// @vitest-environment jsdom

import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { ACCOUNT, TRANSACTION } from "../../testing/fixtures";

const REPEATED: Schemas["UploadIssue"] = {
  row_number: 7,
  line_number: 8,
  code: "duplicate_transaction",
  message: "Transaction already imported",
};

/** The page of a Draft whose file repeats one Transaction, and may add or update others. */
function openDraft(
  repeated: Schemas["UploadIssue"],
  rows: Schemas["BatchTransactionResponse"][] = [],
) {
  const updated = rows.filter((row) => row.was_pending).length;
  return startApp("/uploads/b1", {
    "GET /accounts": () => [{ ...ACCOUNT, draft_batch_id: "b1" }],
    "GET /accounts/aliases/names": () => [],
    "GET /uploads/{batch_id}": () => ({
      batch_id: "b1",
      account_id: "a1",
      status: "draft",
      created_at: "2026-12-30T10:00:00Z",
      balance: { booked: "100.00", available: "100.00" },
      report: {
        counters: {
          total_rows: 1,
          parsed: 1,
          saved: 0,
          updated,
          duplicates: 1,
          skipped: 0,
          foreign_product: 0,
          failed: 0,
        },
        has_internal_errors: false,
        issues_truncated: false,
        duplicates: [repeated],
        skipped: [],
        failed: [],
      },
    }),
    "GET /uploads/{batch_id}/transactions": () => rows,
    "GET /uploads/{batch_id}/missing-payments": () => [],
    "GET /uploads/{batch_id}/known-transactions": () => [
      { ...TRANSACTION, row_number: 7, was_pending: false },
    ],
  });
}

it("shows the Transactions a file repeats, not only where in the file they are", async () => {
  const { user } = await openDraft({ ...REPEATED, transaction_id: "t1" });
  await user.click(await screen.findByRole("button", { name: "Already known: 1" }));

  const row = await screen.findByRole("row", { name: /Example Shop/ });
  expect(within(row).getByRole("cell", { name: "7" })).toBeDefined();
  expect(row.textContent).toContain("£12.00");
  expect(screen.queryByText("Row 7 (line 8):")).toBeNull();
});

it("still says where the repeated rows are when an older report does not know which they are", async () => {
  const { user, backend } = await openDraft(REPEATED);
  await user.click(await screen.findByRole("button", { name: "Already known: 1" }));

  expect(await screen.findByText("Row 7 (line 8):")).toBeDefined();
  expect(backend.sent("GET /uploads/{batch_id}/known-transactions")).toEqual([]);
});

it("lists the payments a file updated apart from what it added, without a click", async () => {
  const added = { ...TRANSACTION, id: "t2", merchant: "Example Bakery", was_pending: false };
  const renamed = {
    ...TRANSACTION,
    id: "t3",
    merchant: "City Transport",
    was_pending: true,
    pending_merchant: "Old Label",
  };
  await openDraft(REPEATED, [
    { ...added, row_number: 2 },
    { ...renamed, row_number: 1 },
  ]);

  const updated = within(await screen.findByRole("region", { name: "Updated: 1" }));
  const row = await updated.findByRole("row", { name: /City Transport/ });
  expect(row.textContent).toContain("was “Old Label”");
  expect(updated.queryByText("Example Bakery")).toBeNull();
});
