// What the User chose to see on the Statistics page. It lives in the address,
// so that a reload and a bookmark keep it, and is sent with every request of
// the page, so that no two parts of it disagree.

import { useSearchParams } from "react-router";
import type { Schemas } from "../../api";

type Currency = Schemas["Currency"];
export type Scale = Schemas["Scale"];

const CURRENCIES = ["GBP", "EUR", "USD"] as const satisfies Currency[];
export const SCALES = ["year", "month", "week"] as const satisfies Scale[];

/**
 * What is switched off, by id. Every request of the page takes these two. They
 * name the hidden and not the shown, so that a Category made later is shown.
 */
export interface Hidden {
  hidden_category_id: string[];
  hidden_account_id: string[];
}

/** The choices as the API takes them; what is not chosen is left out. */
export interface StatisticsView extends Hidden {
  scale: Scale;
  /** Any day of the period. Without one it is the current period, whatever day it is by then. */
  day?: string;
  currency?: Currency;
  /** Payments that cover several months count in parts over them; without it, as they were paid. */
  spread?: true;
}

/**
 * What the charts are made of: the Category Groups, every Category, or the
 * Categories of one group (null for those in none). Kept apart from
 * `StatisticsView`: the figures are the same, so it is not asked of the backend.
 */
export type Breakdown = "groups" | "categories" | { group: string | null };

/** In the years the backend takes: it refuses a slip in the year. */
const DAY = /^20\d{2}-\d{2}-\d{2}$/;
const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** Anything the address has that is no choice is left out, not refused. */
function read(params: URLSearchParams): StatisticsView {
  const day = params.get("day");
  const currency = CURRENCIES.find((each) => each === params.get("currency"));
  const ids = (name: keyof Hidden) => params.getAll(name).filter((each) => ID.test(each));
  return {
    scale: SCALES.find((each) => each === params.get("scale")) ?? "year",
    ...(day && DAY.test(day) && { day }),
    ...(currency && { currency }),
    ...(params.get("spread") === "true" && { spread: true }),
    hidden_category_id: ids("hidden_category_id"),
    hidden_account_id: ids("hidden_account_id"),
  };
}

const NO_GROUP = "no-group";

function readBreakdown(params: URLSearchParams): Breakdown {
  const parts = params.get("parts");
  if (parts === "categories") {
    return parts;
  }
  if (parts === NO_GROUP) {
    return { group: null };
  }
  return parts && ID.test(parts) ? { group: parts } : "groups";
}

function writeBreakdown(params: URLSearchParams, breakdown: Breakdown) {
  if (breakdown === "groups") {
    params.delete("parts");
  } else {
    params.set("parts", breakdown === "categories" ? breakdown : (breakdown.group ?? NO_GROUP));
  }
}

export function useStatisticsView() {
  const [params, setParams] = useSearchParams();

  /** One call per click: a second one in it would start from the same address and undo the first. */
  function choose(change: (current: URLSearchParams) => void) {
    setParams(
      (current) => {
        change(current);
        return current;
      },
      {
        // Looking at the same period another way is not a step: Back leaves the page.
        replace: true,
        // At once: the router would show the new address when React has time for
        // it, and a click before that starts from the old one and undoes the last.
        flushSync: true,
      },
    );
  }

  return {
    view: read(params),
    breakdown: readBreakdown(params),
    chooseBreakdown: (breakdown: Breakdown) =>
      choose((current) => writeBreakdown(current, breakdown)),
    /** Where the charts show this breakdown, for a link: opening a group is a step, as a period is. */
    breakdownPath(breakdown: Breakdown): string {
      const next = new URLSearchParams(params);
      writeBreakdown(next, breakdown);
      return `?${next}`;
    },
    chooseCurrency: (currency: string) => choose((current) => current.set("currency", currency)),
    chooseSpread: (spread: boolean) =>
      choose((current) => (spread ? current.set("spread", "true") : current.delete("spread"))),
    chooseScale: (scale: Scale) => choose((current) => current.set("scale", scale)),
    /** Switches these on or off, all at once. */
    show: (what: keyof Hidden, ids: string[], shown: boolean) =>
      choose((current) => {
        const others = current.getAll(what).filter((each) => !ids.includes(each));
        current.delete(what);
        for (const id of shown ? others : [...others, ...ids]) {
          current.append(what, id);
        }
      }),
    showEverything: () =>
      choose((current) => {
        current.delete("hidden_category_id");
        current.delete("hidden_account_id");
      }),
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
