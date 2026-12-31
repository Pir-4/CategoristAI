// What the User chose to see on the Statistics page. It lives in the address,
// so that a reload and a bookmark keep it, and is sent with every request of
// the page, so that no two parts of it disagree.

import { useSearchParams } from "react-router";
import type { Schemas } from "../../api";

type Currency = Schemas["Currency"];

const CURRENCIES = ["GBP", "EUR", "USD"] as const satisfies Currency[];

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
  currency?: Currency;
}

const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** Anything the address has that is no choice is left out, not refused. */
function read(params: URLSearchParams): StatisticsView {
  const currency = CURRENCIES.find((each) => each === params.get("currency"));
  const ids = (name: keyof Hidden) => params.getAll(name).filter((each) => ID.test(each));
  return {
    ...(currency && { currency }),
    hidden_category_id: ids("hidden_category_id"),
    hidden_account_id: ids("hidden_account_id"),
  };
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
    chooseCurrency: (currency: string) => choose((current) => current.set("currency", currency)),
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
  };
}
