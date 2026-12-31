// One figure of the page: which row it is in, as the API names it, and of which days.

import type { Schemas } from "../../api";
import type { Category } from "../categories/queries";
import type { Line, Statistics } from "./queries";
import type { StatisticsView } from "./view";

export interface RowId {
  row: Schemas["StatisticsRow"];
  /** Of a group and of the total of a Kind. */
  kind?: Kind;
  /** Of a group; left out for the Categories in none. */
  group_id?: string;
  category_id?: string;
}

export type Kind = Schemas["CategoryKind"];

/**
 * Opens what a figure of the row is made of: that of a column, or, for null, the
 * total. `button` is what it was opened with, for the focus to come back to.
 */
export type OpenFigure = (
  row: RowId,
  name: string,
  column: number | null,
  button: HTMLElement,
) => void;

/** A figure that was opened, with the choices it was read with. */
export interface Cell {
  row: RowId;
  /** The days of its column or, for a total, of the whole period. */
  first: string;
  last: string;
  shown: Pick<StatisticsView, "hidden_category_id" | "hidden_account_id" | "spread"> & {
    currency: Schemas["Currency"];
  };
  /** Both as the page calls them. */
  name: string;
  period: string;
  openedWith: HTMLElement;
}

/** Whether there is nothing to open: no data, or a zero. */
export function isNothing(figure: string | null): boolean {
  return figure === null || Number(figure) === 0;
}

/** Whether the figure is of what has no Category: a list to be filed row by row. */
export function isNotFiled({ row }: RowId): boolean {
  return row === "not_filed_in" || row === "not_filed_out";
}

/** Whether money that can be filed is in the figure while it has this Category, or, for null, none. */
export function hasInside({ row, shown }: Cell, category: Category | null): boolean {
  if (category === null) {
    return isNotFiled(row);
  }
  if (shown.hidden_category_id.includes(category.id)) {
    return false;
  }
  switch (row.row) {
    case "category":
      return category.id === row.category_id;
    case "group":
      return category.kind === row.kind && category.group_id === (row.group_id ?? null);
    case "kind":
      return category.kind === row.kind;
    default:
      return false;
  }
}

/** The figure as it now stands; null once the page has no such row or column. */
export function figureOf(statistics: Statistics, { row, first, last }: Cell): string | null {
  const line = lineOf(statistics, row);
  const isOf = (days: { first: string; last: string }) =>
    days.first === first && days.last === last;
  if (isOf(statistics.period)) {
    return line?.total ?? null;
  }
  return line?.figures[statistics.columns.findIndex(isOf)] ?? null;
}

function lineOf(statistics: Statistics, { row, kind, group_id, category_id }: RowId) {
  const kinds = [statistics.spending, statistics.income, statistics.savings];
  const lines: Record<RowId["row"], () => Line | undefined> = {
    interest: () => statistics.interest,
    not_filed_in: () => statistics.not_filed.money_in,
    not_filed_out: () => statistics.not_filed.money_out,
    kind: () => (kind ? statistics[kind] : undefined),
    group: () =>
      kind
        ? statistics[kind].groups.find((each) => each.group_id === (group_id ?? null))
        : undefined,
    category: () =>
      kinds
        .flatMap((each) => each.groups)
        .flatMap((each) => each.categories)
        .find((each) => each.category_id === category_id),
  };
  return lines[row]();
}
