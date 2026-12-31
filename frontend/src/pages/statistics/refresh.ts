// The keys of what the Statistics page reads, and what a write elsewhere does to
// it. In a file that imports no page: the writes of Accounts, Categories and
// splits call it.

import type { QueryClient } from "@tanstack/react-query";
import type { Schemas } from "../../api";
import { changeLists } from "../lists";

export type StatisticsEntry = Schemas["StatisticsEntryResponse"];

/** Every query a figure comes from is under it: the page's figures and the comparison. */
export const STATISTICS = ["statistics"];

/**
 * The lists of what a figure is made of. Not under `STATISTICS`: read again
 * after a change made in one, it would lose the changed row from under the
 * User. `changeRows` and `changeEntries` keep an open one up to date.
 */
export const STATISTICS_ENTRIES = ["statistics-entries"];

/**
 * For every write that can change a figure: money filed, confirmed or split, a
 * Filing Start, a Category's Kind, name, group or place. What is on screen
 * stays until the new figures come; what is not is dropped, so that the page
 * opened next never starts from old ones.
 */
export async function refreshStatistics(queryClient: QueryClient) {
  // An answer still on its way was asked for before the change.
  await queryClient.cancelQueries({ queryKey: STATISTICS });
  queryClient.removeQueries({ queryKey: STATISTICS, type: "inactive" });
  await queryClient.invalidateQueries({ queryKey: STATISTICS });
}

/** Changes what a figure is made of where it is listed; null takes an entry out. */
export function changeEntries(
  queryClient: QueryClient,
  change: (entry: StatisticsEntry) => StatisticsEntry | null,
) {
  changeLists<StatisticsEntry>(queryClient, STATISTICS_ENTRIES, (entries) =>
    entries.map(change).filter((entry) => entry !== null),
  );
}
