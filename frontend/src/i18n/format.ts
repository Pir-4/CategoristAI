// Money and dates the way the current language writes them.

import { LANGUAGES, type Language } from "./language";

/** `2026-02-03`, or a statement's `2026-02-03T10:00:00`, as that calendar day. */
function calendarDay(value: string): Date {
  // Read and written in UTC. A statement carries the bank's own clock and no
  // zone: the browser's would move a row near midnight to another day.
  return new Date(`${value.slice(0, 10)}T00:00:00Z`);
}

export type Format = ReturnType<typeof createFormat>;

export function createFormat(language: Language) {
  const { locale } = LANGUAGES[language];
  const days = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });
  const daysHere = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });
  // `dateStyle` cannot be combined with a weekday, so this one names its parts.
  const weekday = {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  } as const;
  const weekdays = new Intl.DateTimeFormat(locale, weekday);
  const moments = new Intl.DateTimeFormat(locale, {
    ...weekday,
    hour: "2-digit",
    minute: "2-digit",
  });

  const months = new Intl.DateTimeFormat(locale, {
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  const fullMonths = new Intl.DateTimeFormat(locale, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });

  /** The backend sends money as text; two decimals fit a number exactly enough to show. */
  function money(amount: string, currency: string, options?: Intl.NumberFormatOptions): string {
    return new Intl.NumberFormat(locale, { style: "currency", currency, ...options }).format(
      Number(amount),
    );
  }

  const amounts = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const monthNames = new Intl.DateTimeFormat(locale, { month: "short", timeZone: "UTC" });
  const years = new Intl.DateTimeFormat(locale, { year: "numeric", timeZone: "UTC" });

  const daysOfMonth = new Intl.DateTimeFormat(locale, { day: "numeric", timeZone: "UTC" });
  const daysAndMonth = new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
  const daysOfWeek = new Intl.DateTimeFormat(locale, {
    weekday: "short",
    day: "numeric",
    timeZone: "UTC",
  });

  const lists = new Intl.ListFormat(locale, { type: "conjunction", style: "narrow" });
  const counts = new Intl.NumberFormat(locale);
  const shares = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 });

  return {
    /** “Everyday, Joint”. */
    list: (names: string[]) => lists.format(names),
    count: (value: number) => counts.format(value),
    money: (amount: string, currency: string) => money(amount, currency),
    /** Without the currency, for a table that says it once. */
    amount: (amount: string) => amounts.format(Number(amount)),
    /** “12.5%” for `0.125`, a share as the backend rounds it. */
    share: (value: string) => shares.format(Number(value)),
    /** Without its sign: how much, where the words around it say which way it went. */
    unsigned: (amount: string, currency: string) => money(amount.replace("-", ""), currency),
    /** With its sign, a plus too: which way two figures differ. */
    difference: (amount: string, currency: string) =>
      money(amount, currency, { signDisplay: "exceptZero" }),
    day: (value: string) => days.format(calendarDay(value)),
    /** “Feb”, where the year is said beside it. */
    monthName: (value: string) => monthNames.format(calendarDay(value)),
    /** “2–8” or “1”, where the month is said beside it. */
    daysOfMonth: (first: string, last: string) =>
      daysOfMonth.formatRange(calendarDay(first), calendarDay(last)),
    /** “Mon 2”, where the week is said beside it. */
    weekday: (value: string) => daysOfWeek.format(calendarDay(value)),
    year: (value: string) => years.format(calendarDay(value)),
    /** The User's own day at a moment the app recorded, which has a zone: `2026-02-03T23:30:00Z`. */
    dayHere: (instant: string) => daysHere.format(new Date(instant)),
    /**
     * “Tue, 3 Feb 2026, 10:00” for a statement's `2026-02-03T10:00:00`, by the
     * bank's own clock. 00:00 is how a bank that gives no time is stored: the
     * day alone then.
     */
    moment: (value: string) =>
      value.slice(11, 16) === "00:00"
        ? weekdays.format(calendarDay(value))
        : moments.format(new Date(`${value}Z`)),
    /** “1–4 Feb 2026”; one day when both are the same. */
    period: (first: string, last: string) =>
      days.formatRange(calendarDay(first), calendarDay(last)),
    /** “1–26 Dec”, where the year is said beside it. */
    daysAndMonth: (first: string, last: string) =>
      daysAndMonth.formatRange(calendarDay(first), calendarDay(last)),
    /** “November 2026”, by any of its days. */
    month: (value: string) => fullMonths.format(calendarDay(value)),
    /** “Nov 2026 – Oct 2027”. */
    months: (first: string, last: string) =>
      months.formatRange(calendarDay(first), calendarDay(last)),
  };
}
