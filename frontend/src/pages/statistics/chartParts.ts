// What the charts of spending are made of, taken from the figures of the table.

import type { Colours } from "./colours";
import type { KindLines, Line } from "./queries";
import type { Breakdown } from "./view";

/** A piece of the ring and of every column. */
export interface Part extends Line {
  /** An id, or a word without a dot: recharts reads a dot as a path into the data. */
  key: string;
  name: string;
  colour: string;
  /** What a click on it shows: the Categories of a group. A Category has nothing inside. */
  opens?: Breakdown;
}

/**
 * The groups or Categories of spending, in the User's order and with the
 * figures of the table, without those that have none.
 */
export function partsOf(
  spending: KindLines,
  breakdown: Breakdown,
  colours: Colours,
  noGroup: string,
): Part[] {
  if (breakdown === "groups") {
    return spending.groups.filter(hasFigures).map((group) => ({
      key: group.group_id ?? "none",
      name: group.name ?? noGroup,
      colour: colours.group(group.group_id),
      figures: group.figures,
      total: group.total,
      opens: { group: group.group_id },
    }));
  }
  return spending.groups
    .filter((group) => breakdown === "categories" || group.group_id === breakdown.group)
    .flatMap((group) => group.categories)
    .filter(hasFigures)
    .map((category) => ({
      key: category.category_id,
      name: category.name,
      colour: colours.category(category.category_id),
      figures: category.figures,
      total: category.total,
    }));
}

/** A total of zero can still have months: something bought in one and refunded in the next. */
function hasFigures(line: Line): boolean {
  return line.figures.some((figure) => figure !== null && Number(figure) !== 0);
}
