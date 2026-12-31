// @vitest-environment jsdom

import { expect, it } from "vitest";
import { GROCERIES } from "../../testing/fixtures";
import { coloursOf } from "./colours";

const GROUPS = ["Essential", "Everyday", "Fun", "Rare"].map((name) => ({
  id: name,
  name,
  created_at: "2026-12-30T10:00:00Z",
}));

/** As many Categories in each of the groups; without groups, all in none. */
function categoriesIn(sizes: number[], groups = GROUPS) {
  return sizes.flatMap((size, group) =>
    Array.from({ length: size }, (_, place) => ({
      ...GROCERIES,
      id: `${group}-${place}`,
      group_id: groups[group]?.id ?? null,
    })),
  );
}

/** Björn Ottosson's OKLab, and the luminance of WCAG 2. */
function measure(colour: string) {
  const [r = 0, g = 0, b = 0] = [1, 3, 5].map((from) => {
    const channel = Number.parseInt(colour.slice(from, from + 2), 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return {
    luminance: 0.2126 * r + 0.7152 * g + 0.0722 * b,
    lab: [
      0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
    ] as const,
  };
}

function contrast(one: string, other: string): number {
  const [dark = 0, light = 0] = [one, other]
    .map((colour) => measure(colour).luminance)
    .sort((a, b) => a - b);
  return (light + 0.05) / (dark + 0.05);
}

// The owner's 14 kinds of spending, under four headings and under none.
it.each([
  { name: "under four groups", sizes: [6, 4, 3, 1], groups: GROUPS },
  { name: "in no group", sizes: [14], groups: [] },
])("14 Categories $name are told apart on a light and a dark page", ({ sizes, groups }) => {
  const categories = categoriesIn(sizes, groups);
  const colours = categories.map(({ id }) => coloursOf(categories, groups).category(id));

  const apart = colours.flatMap((one, index) =>
    colours.slice(index + 1).map((other) => {
      const [a, b] = [measure(one).lab, measure(other).lab];
      return 100 * Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
    }),
  );
  expect(apart).toHaveLength(91);
  // About 2 is the least a trained eye sees.
  expect(Math.min(...apart)).toBeGreaterThan(8);
  // Mantine's `body` in either colour scheme.
  for (const page of ["#ffffff", "#242424"]) {
    expect(Math.min(...colours.map((colour) => contrast(colour, page)))).toBeGreaterThan(2);
  }
});

it("makes a Category a shade of its group, whose own colour is the first of them", () => {
  const categories = categoriesIn([3, 3]);
  const colours = coloursOf(categories, GROUPS);

  const hue = (colour: string) => {
    const [, a, b] = measure(colour).lab;
    return (Math.atan2(b, a) * 180) / Math.PI;
  };
  for (const [group, { id }] of GROUPS.slice(0, 2).entries()) {
    expect(colours.category(`${group}-0`)).toBe(colours.group(id));
    for (const place of [1, 2]) {
      const turn = Math.abs(hue(colours.category(`${group}-${place}`)) - hue(colours.group(id)));
      expect(Math.min(turn, 360 - turn)).toBeLessThan(20);
    }
  }
});
