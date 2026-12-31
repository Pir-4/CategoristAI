// What a period and its columns are called. The days are the backend's: the page
// works out none of its own.

import type { Format } from "../../i18n";
import type { Column, Statistics } from "./queries";
import type { Scale } from "./view";

type Period = Pick<Statistics["period"], "scale" | "first" | "last">;

/** “2026”, “March 2026”, “2–8 Mar 2026”. */
export function periodName(period: Period, format: Format): string {
  switch (period.scale) {
    case "year":
      return format.year(period.first);
    case "month":
      return format.month(period.first);
    case "week":
      return format.period(period.first, period.last);
  }
}

/** A column of a period of this scale, under its name: “Mar”, “2–8”, “Mon 2”. */
export function columnName(scale: Scale, column: Column, format: Format): string {
  switch (scale) {
    case "year":
      return format.monthName(column.first);
    case "month":
      return format.daysOfMonth(column.first, column.last);
    case "week":
      return format.weekday(column.first);
  }
}

/** A column by itself: “March 2026”, “2–8 Mar 2026”, “2 Mar 2026”. */
export function columnFullName(scale: Scale, column: Column, format: Format): string {
  const closer = COLUMN_SCALE[scale];
  return closer === null
    ? format.day(column.first)
    : periodName({ ...column, scale: closer }, format);
}

/** What a column opens as. A day is the closest look there is. */
export const COLUMN_SCALE = { year: "month", month: "week", week: null } as const satisfies Record<
  Scale,
  Scale | null
>;
