// Months as the API writes them: their first day, `2026-11-01`.

import type { Schemas } from "../../api";

/** The month `count` months after the one this day is in, or before it. */
export function addMonths(day: string, count: number): string {
  const month = new Date(`${day.slice(0, 7)}-01T00:00:00Z`);
  month.setUTCMonth(month.getUTCMonth() + count);
  return month.toISOString().slice(0, 10);
}

/** The last month a payment covers (GLOSSARY: Spread Payment). */
export function lastMonth({ first_month, months }: Schemas["SpreadResponse"]): string {
  return addMonths(first_month, months - 1);
}
