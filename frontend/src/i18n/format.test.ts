import { expect, it } from "vitest";
import { createFormat } from "./format";

it.each(["en", "ru"] as const)("keeps the names of a list apart in %s", (language) => {
  // As a unit, which is what it had been, Russian puts only spaces between them.
  expect(createFormat(language).list(["Everyday", "Joint"])).toBe("Everyday, Joint");
});
