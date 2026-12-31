// @vitest-environment jsdom

import { screen, waitFor, waitForElementToBeRemoved, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Schemas } from "../../api";
import { startApp } from "../../testing/app";
import { type Routes, refusal } from "../../testing/backend";
import { pickUp } from "../../testing/dragging";
import { GROCERIES } from "../../testing/fixtures";
import { placed } from "../arranging";

type Category = Schemas["CategoryResponse"];
type CategoryGroup = Schemas["CategoryGroupResponse"];

const DESCRIBED: Category = { ...GROCERIES, description: "Food for the week" };
const TRAVEL: Category = { ...GROCERIES, id: "c2", name: "Travel", is_active: false };
const BOOKS: Category = { ...GROCERIES, id: "c3", name: "Books" };

const ESSENTIAL: CategoryGroup = { id: "g1", name: "Essential" };
const WORK: CategoryGroup = { id: "g2", name: "Work" };

/** What the list says, row by row, without its header. */
function rows() {
  const [, ...others] = screen.getAllByRole("row");
  return others.map((row) => {
    const [heading] = within(row).queryAllByRole("rowheader");
    return (heading ?? within(row).getAllByRole("cell")[0])?.textContent;
  });
}

it("offers to bring back an archived Category that holds the name", async () => {
  // Given an archived Category, left out of the list.
  let travel = TRAVEL;
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => [GROCERIES, travel],
    "GET /category-groups": () => [],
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
  let groceries = DESCRIBED;
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => [groceries],
    "GET /category-groups": () => [],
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
    { description: null },
  ]);
});

it("renames a Category without taking back what another tab has changed", async () => {
  // Given a form open on a Category that another tab then puts into a group.
  let groceries = DESCRIBED;
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => [groceries],
    "GET /category-groups": () => [ESSENTIAL],
    "PATCH /categories/{category_id}": ({ body }) => {
      groceries = { ...groceries, ...(body as Partial<Category>) };
      return groceries;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Actions for Groceries" }));
  await user.click(await screen.findByRole("menuitem", { name: "Edit" }));
  const panel = await screen.findByRole("dialog", { name: "Edit category" });
  groceries = { ...DESCRIBED, group_id: "g1" };

  // When the User renames it here.
  await user.type(within(panel).getByRole("textbox", { name: "Name" }), " and home");
  await user.click(within(panel).getByRole("button", { name: "Save" }));
  await waitForElementToBeRemoved(panel);

  // Then nothing but the name is sent, and the group stays.
  expect(backend.sent("PATCH /categories/{category_id}").map((each) => each.body)).toEqual([
    { name: "Groceries and home" },
  ]);
  expect(rows()).toEqual(["Essential", "Groceries and homeFood for the week"]);
});

it("changes the Kind of an archived Category, and shows what is not spending", async () => {
  // Given a group with a Category of each Kind, the income archived by mistake as spending.
  let salary: Category = { ...TRAVEL, name: "Salary", group_id: "g1" };
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => [
      { ...GROCERIES, group_id: "g1" },
      salary,
      { ...BOOKS, name: "Broker", group_id: "g1", kind: "savings" },
    ],
    "GET /category-groups": () => [ESSENTIAL],
    "PATCH /categories/{category_id}": ({ body }) => {
      salary = { ...salary, ...(body as Partial<Category>) };
      return salary;
    },
  });
  await user.click(await screen.findByRole("switch", { name: "Show archived" }));
  expect(rows()).toEqual(["Essential", "Groceries", "SalaryArchived", "BrokerSavings"]);

  // When the User opens it and says it is income.
  await user.click(screen.getByRole("button", { name: "Actions for Salary" }));
  await user.click(await screen.findByRole("menuitem", { name: "Edit" }));
  const panel = await screen.findByRole("dialog", { name: "Edit category" });
  const radio = (name: string) => within(panel).getByRole<HTMLInputElement>("radio", { name });
  expect(radio("Spending").checked).toBe(true);
  await user.click(radio("Income"));
  await user.click(within(panel).getByRole("button", { name: "Save" }));
  await waitForElementToBeRemoved(panel);

  // Then that alone is sent, and its row says so.
  expect(backend.sent("PATCH /categories/{category_id}").map((each) => each.body)).toEqual([
    { kind: "income" },
  ]);
  expect(rows()).toEqual(["Essential", "Groceries", "SalaryIncomeArchived", "BrokerSavings"]);
});

it("creates a Category of the Kind that was chosen", async () => {
  // Given a User without Categories.
  let categories: Category[] = [];
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => categories,
    "GET /category-groups": () => [],
    "POST /categories": ({ body }) => {
      const created = { ...GROCERIES, name: body.name, kind: body.kind };
      categories = [created];
      return created;
    },
  });

  // When they add one, and change nothing but its name and its Kind.
  await user.click(await screen.findByRole("button", { name: "Add category" }));
  const panel = await screen.findByRole("dialog", { name: "Add category" });
  expect(within(panel).getByRole<HTMLInputElement>("radio", { name: "Spending" }).checked).toBe(
    true,
  );
  await user.type(within(panel).getByRole("textbox", { name: "Name" }), "Broker");
  await user.click(within(panel).getByRole("radio", { name: "Savings" }));
  await user.click(within(panel).getByRole("button", { name: "Add category" }));
  await waitForElementToBeRemoved(panel);

  // Then that Kind is sent.
  expect(backend.sent("POST /categories")).toMatchObject([
    { body: { name: "Broker", kind: "savings" } },
  ]);
  expect(rows()).toEqual(["BrokerSavings"]);
});

it("lists Categories under their groups, an empty group too, and those without one last", async () => {
  // Given a group with a Category, a group without, and a Category in none.
  await startApp("/categories", {
    "GET /categories": () => [BOOKS, { ...GROCERIES, group_id: "g1" }],
    "GET /category-groups": () => [ESSENTIAL, WORK],
  });
  await screen.findByRole("cell", { name: "Groceries" });

  // Then each is under its heading.
  expect(rows()).toEqual([
    "Essential",
    "Groceries",
    "Work",
    "No categories here yet. Drag one here, or move it from its menu.",
    "Without a group",
    "Books",
  ]);
});

it("takes a Category out of its group", async () => {
  // Given a Category in a group.
  let groceries: Category = { ...GROCERIES, group_id: "g1" };
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => [groceries],
    "GET /category-groups": () => [ESSENTIAL],
    "PATCH /categories/{category_id}": ({ body }) => {
      groceries = { ...groceries, ...(body as Partial<Category>) };
      return groceries;
    },
  });
  await user.click(await screen.findByRole("button", { name: "Actions for Groceries" }));
  await user.click(await screen.findByRole("menuitem", { name: "Edit" }));

  // When the User chooses no group in its form and saves.
  const panel = await screen.findByRole("dialog", { name: "Edit category" });
  const field = within(panel).getByRole<HTMLInputElement>("combobox", { name: "Group" });
  expect(field.value).toBe("Essential");
  await user.click(field);
  await user.click(await screen.findByRole("option", { name: "Without a group" }));
  await user.click(within(panel).getByRole("button", { name: "Save" }));
  await waitForElementToBeRemoved(panel);

  // Then the backend is told so in as many words: a group left out would stay.
  expect(backend.sent("PATCH /categories/{category_id}").map((each) => each.body)).toEqual([
    { group_id: null },
  ]);
  expect(rows().slice(-2)).toEqual(["Without a group", "Groceries"]);
});

it("says what stays before it deletes a group, and shows its Categories without one", async () => {
  // Given a group with a Category, and a backend that empties the reference.
  let groups = [ESSENTIAL];
  let groceries: Category = { ...GROCERIES, group_id: "g1" };
  const { user, backend } = await startApp("/categories", {
    "GET /categories": () => [groceries],
    "GET /category-groups": () => groups,
    "DELETE /category-groups/{group_id}": () => {
      groups = [];
      groceries = { ...groceries, group_id: null };
      return undefined;
    },
  });

  // When the User chooses to delete it, they are told first.
  await user.click(await screen.findByRole("button", { name: "Actions for the group Essential" }));
  await user.click(await screen.findByRole("menuitem", { name: "Delete" }));
  const question = await screen.findByRole("dialog", { name: "Delete group?" });
  expect(question.textContent).toContain("Its categories stay");
  expect(backend.sent("DELETE /category-groups/{group_id}")).toEqual([]);

  // Then, agreed to, only the heading goes.
  await user.click(within(question).getByRole("button", { name: "Delete" }));
  await waitForElementToBeRemoved(question);
  expect(backend.sent("DELETE /category-groups/{group_id}").map((each) => each.path)).toEqual([
    { group_id: "g1" },
  ]);
  expect(rows()).toEqual(["Groceries"]);
});

/**
 * Two groups, and a backend that keeps where each is put. Essential holds
 * Groceries, an archived Travel and Books, in this order; Work is empty.
 */
function arranged() {
  const state = {
    groups: [ESSENTIAL, WORK],
    categories: [GROCERIES, TRAVEL, BOOKS].map((each): Category => ({ ...each, group_id: "g1" })),
  };
  const routes: Routes = {
    "GET /categories": () => state.categories,
    "GET /category-groups": () => state.groups,
    "PATCH /categories/{category_id}": ({ path, body }) => {
      state.categories = state.categories.map((each) =>
        each.id === path.category_id ? { ...each, ...(body as Partial<Category>) } : each,
      );
      return state.categories[0] as Category;
    },
    "PUT /categories/{category_id}/place": ({ path, body }) => {
      const moved = state.categories.find((each) => each.id === path.category_id) as Category;
      state.categories = placed(
        state.categories,
        { ...moved, group_id: body.group_id },
        body.before_id,
      );
      return undefined;
    },
    "PUT /category-groups/{group_id}/place": ({ path, body }) => {
      const moved = state.groups.find((each) => each.id === path.group_id) as CategoryGroup;
      state.groups = placed(state.groups, moved, body.before_id);
      return undefined;
    },
  };
  return routes;
}

const EMPTY = "No categories here yet. Drag one here, or move it from its menu.";

it("moves a Category to another group from its menu", async () => {
  const { user, backend } = await startApp("/categories", arranged());
  await user.click(await screen.findByRole("button", { name: "Actions for Groceries" }));
  await user.click(await screen.findByRole("menuitem", { name: "Move to a group" }));

  // Where it is now is chosen already.
  const window = await screen.findByRole("dialog", { name: "Move to a group" });
  const radio = (name: string) => within(window).getByRole<HTMLInputElement>("radio", { name });
  expect(radio("Essential").checked).toBe(true);

  await user.click(radio("Work"));
  await user.click(within(window).getByRole("button", { name: "Move" }));
  await waitForElementToBeRemoved(window);

  expect(backend.sent("PATCH /categories/{category_id}").map((each) => each.body)).toEqual([
    { group_id: "g2" },
  ]);
  expect(rows()).toEqual(["Essential", "Books", "Work", "Groceries"]);
});

it("moves a Category by dragging it to another group, and out of any", async () => {
  const { backend } = await startApp("/categories", arranged());

  // When it is dropped on another group; its own does not take it.
  let held = await pickUp("cell", "Groceries");
  await screen.findByRole("rowheader", { name: "Without a group" });
  expect(held.dropOn("rowheader", "Essential")).toBe(false);
  expect(held.dropOn("rowheader", "Work")).toBe(true);
  await waitFor(() => expect(rows()).toEqual(["Essential", "Books", "Work", "Groceries"]));

  // And then on "Without a group", which is there only while something is dragged.
  expect(screen.queryByRole("rowheader", { name: "Without a group" })).toBeNull();
  held = await pickUp("cell", "Groceries");
  await screen.findByRole("rowheader", { name: "Without a group" });
  held.dropOn("rowheader", "Without a group");
  await waitFor(() =>
    expect(rows()).toEqual(["Essential", "Books", "Work", EMPTY, "Without a group", "Groceries"]),
  );

  expect(backend.sent("PUT /categories/{category_id}/place").map((each) => each.body)).toEqual([
    { group_id: "g2", before_id: null },
    { group_id: null, before_id: null },
  ]);
});

it("puts a dragged Category before or after the row it is dropped on", async () => {
  const { backend } = await startApp("/categories", arranged());

  // On the upper half of a row it lands before it; where it is already is no place.
  let held = await pickUp("cell", "Books");
  await screen.findByRole("rowheader", { name: "Without a group" });
  expect(held.dropOn("cell", "Books", "top")).toBe(false);
  expect(held.dropOn("cell", "Groceries", "top")).toBe(true);
  await waitFor(() => expect(rows().slice(0, 3)).toEqual(["Essential", "Books", "Groceries"]));

  // On the lower half it lands after it, and before the archived one that is not shown.
  held = await pickUp("cell", "Books");
  await screen.findByRole("rowheader", { name: "Without a group" });
  expect(held.dropOn("cell", "Groceries", "bottom")).toBe(true);
  await waitFor(() => expect(rows().slice(0, 3)).toEqual(["Essential", "Groceries", "Books"]));

  expect(backend.sent("PUT /categories/{category_id}/place").map((each) => each.body)).toEqual([
    { group_id: "g1", before_id: "c1" },
    { group_id: "g1", before_id: "c2" },
  ]);
});

it("changes the order from the menus, past what is not shown", async () => {
  const { user, backend } = await startApp("/categories", arranged());
  async function choose(menu: string, item: string) {
    await user.click(await screen.findByRole("button", { name: menu }));
    // Not while the last change is being saved.
    const button = await screen.findByRole<HTMLButtonElement>("menuitem", { name: item });
    await waitFor(() => expect(button.disabled).toBe(false));
    await user.click(button);
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
  }

  // A step up goes past the row above on the page, not to the archived one between them.
  await choose("Actions for Books", "Move up");
  await waitFor(() => expect(rows().slice(0, 3)).toEqual(["Essential", "Books", "Groceries"]));
  await choose("Actions for the group Essential", "Move down");
  await waitFor(() => expect(rows()).toEqual(["Work", EMPTY, "Essential", "Books", "Groceries"]));

  const [category] = backend.sent("PUT /categories/{category_id}/place");
  expect(category?.body).toEqual({ group_id: "g1", before_id: "c1" });
  const [group] = backend.sent("PUT /category-groups/{group_id}/place");
  expect([group?.path, group?.body]).toEqual([{ group_id: "g1" }, { before_id: null }]);
});

it("drags a group by its heading, whatever row of the other one it is dropped on", async () => {
  await startApp("/categories", arranged());
  const held = await pickUp("rowheader", "Work");
  expect(held.dropOn("cell", "Groceries", "top")).toBe(true);
  await waitFor(() => expect(rows()).toEqual(["Work", EMPTY, "Essential", "Groceries", "Books"]));

  // And below it on the lower half.
  const again = await pickUp("rowheader", "Work");
  expect(again.dropOn("cell", "Groceries", "bottom")).toBe(true);
  await waitFor(() => expect(rows()).toEqual(["Essential", "Groceries", "Books", "Work", EMPTY]));
});

it("puts a dragged Category back and says why when it could not be moved", async () => {
  await startApp("/categories", {
    ...arranged(),
    "PUT /categories/{category_id}/place": () => refusal(422, "place_not_found"),
  });
  const held = await pickUp("cell", "Groceries");
  await screen.findByRole("rowheader", { name: "Without a group" });
  held.dropOn("rowheader", "Work");

  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Could not change the order");
  expect(rows()).toEqual(["Essential", "Groceries", "Books", "Work", EMPTY]);
});
