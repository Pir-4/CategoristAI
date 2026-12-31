// The colours of the charts. A Category Group has a hue and its Categories are
// shades of it; a Category in no group has a hue of its own. Both go by their
// place in the User's order over everything there is, never by what a chart
// happens to show: what is switched off recolours nothing.

import { type Category, type CategoryGroup, underGroups } from "../categories/queries";

/**
 * A row is a hue, its shades in the order they are given out.
 *
 * Found by a search and not by eye: the first shades of neighbouring rows, and
 * any two of 14 Categories, stay apart in OKLab, neighbours for a colour-blind
 * reader too, and each has a contrast of 2 on Mantine's light and dark
 * background. `colours.test.ts` holds a change to that.
 */
const SHADES = [
  // magenta
  ["#ba4da0", "#ee85e1", "#902880", "#c9a3c1", "#754d60", "#b385a3", "#964a7d", "#df70c4"],
  // green
  ["#089555", "#53ce72", "#046d36", "#96bc9e", "#376654", "#71a384", "#067d4d", "#1dbc6b"],
  // blue
  ["#267cdf", "#6cb7ff", "#015ba6", "#95b4d7", "#4c5a7d", "#7a97c0", "#3a69ad", "#50a0ff"],
  // ochre
  ["#ab6f01", "#f79807", "#7f4e01", "#cbab88", "#6b5832", "#af8f64", "#8d5e05", "#d88c04"],
  // violet
  ["#5146b5", "#aaadd7", "#5e5479", "#928fbf", "#675ca9", "#948dfe", "#7669dc", "#a0a8ff"],
  // olive
  ["#466702", "#a7b990", "#476445", "#849f72", "#4b7728", "#7ab22c", "#5a8f04", "#99c336"],
  // teal
  ["#10cbc2", "#036966", "#84beba", "#2c646c", "#5ea3a4", "#02787b", "#0eb5b4", "#048f90"],
  // rose
  ["#9b2065", "#d0a2b6", "#784c55", "#b98396", "#9e4869", "#ec6ba6", "#c64882", "#fe7fc2"],
] as const;

/** For what has no hue: all the Categories without a group taken as one part. */
const NEUTRAL = "#868e96";

/** Past the last hue they come round again, their shades from the other end. */
function shade(hue: number, place: number): string {
  const shades = SHADES[hue % SHADES.length] ?? [];
  const round = Math.floor(hue / SHADES.length);
  return shades[(place + round * (shades.length - 1)) % shades.length] ?? NEUTRAL;
}

export interface Colours {
  category: (id: string) => string;
  /** Null is no group. */
  group: (id: string | null) => string;
}

/** `categories` and `groups` are all the User has: the archived and the hidden too. */
export function coloursOf(categories: Category[], groups: CategoryGroup[]): Colours {
  const byCategory = new Map<string, string>();
  const byGroup = new Map<string, string>();
  for (const [index, section] of underGroups(categories, groups).entries()) {
    if (section.group) {
      byGroup.set(section.group.id, shade(index, 0));
    }
    for (const [place, { id }] of section.categories.entries()) {
      // Those in no group come last, so the hues after the groups' are theirs.
      byCategory.set(id, section.group ? shade(index, place) : shade(index + place, 0));
    }
  }
  return {
    category: (id) => byCategory.get(id) ?? NEUTRAL,
    group: (id) => (id === null ? undefined : byGroup.get(id)) ?? NEUTRAL,
  };
}
