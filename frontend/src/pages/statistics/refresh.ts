// The key of everything the Statistics page reads, and its way to go stale. In
// a file that imports no other page: the writes of Accounts, Categories and
// splits call it.

import type { QueryClient } from "@tanstack/react-query";

/** Every query a figure comes from is under it. */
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
