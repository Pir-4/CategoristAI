import { describe, expect, it } from "vitest";
import { detectLanguage } from "./language";

describe("detectLanguage", () => {
  it.each([
    ["a regional tag", ["ru-RU", "en"], "ru"],
    ["the first one the app speaks, not the first listed", ["de", "ru", "en"], "ru"],
    ["the browser's order when it speaks both", ["en-GB", "ru"], "en"],
    ["English when it speaks none", ["de", "fr"], "en"],
    ["English for a tag that is a property of every object", ["constructor"], "en"],
  ])("takes %s", (_case, preferred, expected) => {
    expect(detectLanguage(preferred)).toBe(expected);
  });
});
