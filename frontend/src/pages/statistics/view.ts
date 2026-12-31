// What the User chose to see on the Statistics page. It lives in the address,
// so that a reload and a bookmark keep it, and is sent with every request of
// the page, so that no two parts of it disagree.

import { useSearchParams } from "react-router";
import type { Schemas } from "../../api";

type Currency = Schemas["Currency"];

const CURRENCIES = ["GBP", "EUR", "USD"] as const satisfies Currency[];

/** The choices as the API takes them; what is not chosen is left out. */
export interface StatisticsView {
  currency?: Currency;
}

/** Anything the address has that is no choice is left out, not refused. */
function read(params: URLSearchParams): StatisticsView {
  const currency = CURRENCIES.find((each) => each === params.get("currency"));
  return { ...(currency && { currency }) };
}

export function useStatisticsView() {
  const [params, setParams] = useSearchParams();
  return {
    view: read(params),
    chooseCurrency: (currency: string) =>
      setParams(
        (current) => {
          current.set("currency", currency);
          return current;
        },
        // Looking at the same period another way is not a step: Back leaves the page.
        { replace: true },
      ),
  };
}
