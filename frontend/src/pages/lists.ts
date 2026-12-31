// What a write does to the lists already read. Of no page: the writes of the
// Accounts, of splits and of the Statistics all change what others have read.

import type { QueryClient } from "@tanstack/react-query";

/**
 * Reads again, and drops an answer that is still on its way: it was asked for
 * before the change. Invalidating alone would wait for it when it is the first.
 */
export async function readAgain(queryClient: QueryClient, queryKey: string[]) {
  await queryClient.cancelQueries({ queryKey });
  await queryClient.invalidateQueries({ queryKey });
}

/** Changes the lists under a key where they stand, without reading them again. */
export function changeLists<T>(
  queryClient: QueryClient,
  queryKey: string[],
  change: (list: T[]) => T[],
) {
  queryClient.setQueriesData<T[]>({ queryKey }, (list) => list && change(list));
  if (queryClient.isFetching({ queryKey }) > 0) {
    // It was asked for before the change was saved, and would take it back.
    void readAgain(queryClient, queryKey);
  }
}
