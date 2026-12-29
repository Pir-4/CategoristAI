// Money and dates the way the current language writes them.

import { LANGUAGES, type Language } from "./language";

/** `2026-02-03`, or a statement's `2026-02-03T10:00:00`, as that calendar day. */
function calendarDay(value: string): Date {
  // Read and written in UTC. A statement carries the bank's own clock and no
  // zone: the browser's would move a row near midnight to another day.
  return new Date(`${value.slice(0, 10)}T00:00:00Z`);
}

export function createFormat(language: Language) {
  const { locale } = LANGUAGES[language];
  const days = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });

  /** The backend sends money as text; two decimals fit a number exactly enough to show. */
  function money(amount: string, currency: string, options?: Intl.NumberFormatOptions): string {
    return new Intl.NumberFormat(locale, { style: "currency", currency, ...options }).format(
      Number(amount),
    );
  }

  const counts = new Intl.NumberFormat(locale);

  return {
    count: (value: number) => counts.format(value),
    money: (amount: string, currency: string) => money(amount, currency),
    /** With its sign, a plus too: which way two figures differ. */
    difference: (amount: string, currency: string) =>
      money(amount, currency, { signDisplay: "exceptZero" }),
    day: (value: string) => days.format(calendarDay(value)),
    /** “1–4 Feb 2026”; one day when both are the same. */
    period: (first: string, last: string) =>
      days.formatRange(calendarDay(first), calendarDay(last)),
  };
}
