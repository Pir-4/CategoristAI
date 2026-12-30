// @vitest-environment jsdom

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";
import { pickUp } from "../../testing/dragging";
import { ACCOUNT } from "../../testing/fixtures";
import { placed } from "../arranging";

type Account = Schemas["AccountResponse"];

/** Three Accounts, the second one closed, and a backend that keeps where each is put. */
function threeAccounts(): Routes {
  let accounts: Account[] = [
    { ...ACCOUNT, id: "a1", name: "Everyday" },
    { ...ACCOUNT, id: "a2", name: "Old", is_active: false },
    { ...ACCOUNT, id: "a3", name: "Holiday" },
  ];
  return {
    "GET /accounts": () => accounts,
    "GET /accounts/balances": () => [],
    "GET /accounts/left-to-file": () => [],
    "GET /institutions": () => [],
    "PUT /accounts/{account_id}/place": ({ path, body }) => {
      const moved = accounts.find((each) => each.id === path.account_id) as Account;
      accounts = placed(accounts, moved, body.before_id);
      return undefined;
    },
  };
}

function names() {
  const [, ...rows] = screen.getAllByRole("row");
  return rows.map((row) => within(row).getAllByRole("link")[0]?.textContent);
}

it("keeps the Accounts in the order the User drags or moves them into", async () => {
  const { user, backend } = await startApp("/accounts", threeAccounts());

  // When one is dragged above the first.
  let held = await pickUp("cell", "Holiday");
  expect(held.dropOn("cell", "Everyday", "top")).toBe(true);
  await waitFor(() => expect(names()).toEqual(["Holiday", "Everyday"]));

  // And then moved below it from its menu.
  await user.click(screen.getByRole("button", { name: "Actions for Holiday" }));
  await user.click(await screen.findByRole("menuitem", { name: "Move down" }));
  await waitFor(() => expect(names()).toEqual(["Everyday", "Holiday"]));

  // And the other one dragged below it.
  held = await pickUp("cell", "Everyday");
  expect(held.dropOn("cell", "Holiday", "bottom")).toBe(true);
  await waitFor(() => expect(names()).toEqual(["Holiday", "Everyday"]));

  // Then each stands right after the one it passed, before the closed one.
  expect(
    backend
      .sent("PUT /accounts/{account_id}/place")
      .map(({ path, body }) => [path.account_id, body.before_id]),
  ).toEqual([
    ["a3", "a1"],
    ["a3", "a2"],
    ["a1", "a2"],
  ]);
});

it("puts an Account back and says why when it could not be moved", async () => {
  const { user } = await startApp("/accounts", {
    ...threeAccounts(),
    "PUT /accounts/{account_id}/place": () => refusal(422, "place_not_found"),
  });
  await user.click(await screen.findByRole("button", { name: "Actions for Holiday" }));
  await user.click(await screen.findByRole("menuitem", { name: "Move up" }));

  expect((await screen.findByRole("alert")).textContent).toContain("Could not change the order");
  expect(names()).toEqual(["Everyday", "Holiday"]);
});
