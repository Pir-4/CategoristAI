// @vitest-environment jsdom

import { expect, it } from "vitest";
import { GROCERIES } from "../../testing/fixtures";
import { partsOf } from "./chartParts";
import { coloursOf } from "./colours";

it("keeps the colour of every other Category when one is switched off", () => {
  // Given three Categories in no group, each with a colour of its own.
  const all = ["Rent", "Food", "Books"].map((name) => ({ ...GROCERIES, id: name, name }));
  const two = { figures: ["2.00"], total: "2.00" };
  const drawn = (names: string[]) =>
    partsOf(
      {
        ...two,
        groups: [
          {
            ...two,
            group_id: null,
            name: null,
            categories: names.map((name) => ({ ...two, category_id: name, name })),
          },
        ],
      },
      "categories",
      coloursOf(all, []),
      "No group",
    ).map(({ name, colour }) => [name, colour]);
  const before = drawn(["Rent", "Food", "Books"]);

  // When the backend leaves the first out, then the others look as before.
  expect(drawn(["Food", "Books"])).toEqual(before.slice(1));
});
