// What the User chose to see on the Statistics page. It lives in the address,
// so that a reload and a bookmark keep it, and is sent with every request of
// the page, so that no two parts of it disagree.

import { useSearchParams } from "react-router";
import type { Schemas } from "../../api";

type Currency = Schemas["Currency"];
export type Scale = Schemas["Scale"];

const CURRENCIES = ["GBP", "EUR", "USD"] as const satisfies Currency[];
export const SCALES = ["year", "month", "week"] as const satisfies Scale[];

/** The choices as the API takes them; what is not chosen is left out. */
export interface StatisticsView {
  scale: Scale;
  /** Any day of the period. Without one it is the current period, whatever day it is by then. */
  day?: string;
  currency?: Currency;
}

/** Anything the address has that is no choice is left out, not refused. */
function read(params: URLSearchParams): StatisticsView {
  const day = params.get("day");
  const currency = CURRENCIES.find((each) => each === params.get("currency"));
  return {
    scale: SCALES.find((each) => each === params.get("scale")) ?? "year",
    ...(day && /^\d{4}-\d{2}-\d{2}$/.test(day) && { day }),
    ...(currency && { currency }),
  };
}

export function useStatisticsView() {
  const [params, setParams] = useSearchParams();
  const view = read(params);

  /**
   * One choice, in one write: a second in the same handler would start from the
   * same address and lose the first. Looking at the same money another way is
   * not a step, so Back leaves the page.
   */
  function choose(name: string, value: string) {
    setParams(
      (current) => {
        current.set(name, value);
        return current;
      },
      { replace: true },
    );
  }

  return {
    view,
    chooseCurrency: (currency: string) => choose("currency", currency),
    chooseScale: (scale: Scale) => choose("scale", scale),
    /**
     * Where another period is, the other choices kept, for a link: opening one
     * is a step, and Back returns from it. The day is one the backend gave;
     * null is the current period.
     */
    periodPath(scale: Scale, day: string | null): string {
      const next = new URLSearchParams(params);
      next.set("scale", scale);
      if (day === null) {
        next.delete("day");
      } else {
        next.set("day", day);
      }
      return `?${next}`;
    },
  };
}
