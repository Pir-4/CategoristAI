// @vitest-environment jsdom

import { screen, waitForElementToBeRemoved, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { refusal } from "../../testing/backend";

type Category = Schemas["CategoryResponse"];

const GROCERIES: Category = {
  id: "c1",
  name: "Groceries",
  description: "Food for the week",
  is_active: true,
  created_at: "2026-12-30T10:00:00Z",
};
const TRAVEL: Category = { ...GROCERIES, id: "c2", name: "Travel", is_active: false };

it("offers to bring back an archived Category that holds the name", async () => {
  // Given an archived Category, left out of the list.
  let travel = TRAVEL;
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => [GROCERIES, travel],
    "POST /categories": () =>
      refusal(409, "category_name_taken_by_archived", { archived_category_id: "c2" }),
    "PATCH /categories/{category_id}": ({ body }) => {
      travel = { ...travel, ...(body as Partial<Category>) };
      return travel;
    },
  });
  await screen.findByRole("cell", { name: /Groceries/ });
  expect(screen.queryByRole("cell", { name: /Travel/ })).toBeNull();

  // When the User names a new one the same, and takes up the offer.
  await user.click(screen.getByRole("button", { name: "Add category" }));
  const panel = await screen.findByRole("dialog", { name: "Add category" });
  await user.type(within(panel).getByRole("textbox", { name: "Name" }), "travel");
  await user.click(within(panel).getByRole("button", { name: "Add category" }));
  await user.click(await within(panel).findByRole("button", { name: "Bring back “Travel”" }));

  // Then that very Category is back in the list, and nothing else about it changed.
  expect(await screen.findByRole("cell", { name: /Travel/ })).toBeDefined();
  const [change, ...others] = backend.sent("PATCH /categories/{category_id}");
  expect(others).toEqual([]);
  expect(change?.path).toEqual({ category_id: "c2" });
  expect(change?.body).toEqual({ is_active: true });
  await waitForElementToBeRemoved(panel);
});

it("clears a description by emptying it", async () => {
  // Given a Category with a description.
  let groceries = GROCERIES;
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => [groceries],
    "PATCH /categories/{category_id}": ({ body }) => {
      groceries = { ...groceries, ...(body as Partial<Category>) };
      return groceries;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Actions for Groceries" }));
  await user.click(await screen.findByRole("menuitem", { name: "Edit" }));

  // When the User empties it and saves.
  const panel = await screen.findByRole("dialog", { name: "Edit category" });
  await user.clear(within(panel).getByRole("textbox", { name: "Description" }));
  await user.click(within(panel).getByRole("button", { name: "Save" }));
  await waitForElementToBeRemoved(panel);

  // Then the backend is told there is none: it refuses an empty text.
  expect(backend.sent("PATCH /categories/{category_id}").map((each) => each.body)).toEqual([
    { name: "Groceries", description: null },
  ]);
});
