import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Schemas, unwrap } from "../../api";
import { refreshStatistics, STATISTICS_ENTRIES } from "../statistics/refresh";

export type Account = Schemas["AccountResponse"];
export type Balance = Schemas["BalanceResponse"];
export type Institution = Schemas["InstitutionResponse"];
export type AliasPreview = Schemas["AliasPreviewResponse"];
export type AliasAgreement = Pick<
  Schemas["AccountUpdate"],
  "clear_categories" | "categorised_fingerprint"
>;
export type TransferName = Schemas["TransferNameResponse"];
export type StatisticsEntry = Schemas["StatisticsEntryResponse"];

/** The list's key, for a write elsewhere that changes what it shows. */
export const ACCOUNTS = ["accounts"];

/**
 * The key every Upload Batch and its rows are under. Here and not beside them:
 * `../uploads/queries.ts` already reads from this file, and not the other way.
 */
export const BATCHES = ["batches"];

/**
 * Every Account of the User, closed ones included, in the order the User put
 * them in; until then the main ones come before the savings.
 */
export function useAccounts() {
  return useQuery({
    queryKey: ACCOUNTS,
    queryFn: () => unwrap(api.GET("/api/v1/accounts")),
  });
}

/** Everything read from the confirmed history: the Balances, the history, what of it is left to file. */
const CONFIRMED = ["confirmed"];

/**
 * The confirmed Balance of every Account, by its id. A query of its own, not
 * a part of the list: adding up a long history must not hold the list back,
 * nor a failure take it down.
 */
export function useBalances() {
  return useQuery({
    queryKey: [...CONFIRMED, "balances"],
    queryFn: () => unwrap(api.GET("/api/v1/accounts/balances")),
    select: (balances) => new Map(balances.map((each) => [each.account_id, each])),
  });
}

const historyOf = (accountId: string) => [...CONFIRMED, "history", accountId];

/** The confirmed Transactions of one Account by Purchase Day, the newest first. */
export function useAccountHistory(id: string) {
  return useQuery({
    queryKey: historyOf(id),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/accounts/{account_id}/transactions", {
          params: { path: { account_id: id } },
        }),
      ),
  });
}

/**
 * What the last confirmed statement was compared with, and how far apart the
 * two were. Null for an Account that has none.
 */
export function useLastReconciliation(id: string) {
  return useQuery({
    queryKey: [...CONFIRMED, "reconciliations", id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/accounts/{account_id}/reconciliations", {
          params: { path: { account_id: id } },
        }),
      ),
    // The newest first.
    select: ([last = null]) => last,
  });
}

const leftToFileOf = (accountId: string) => [...CONFIRMED, "left-to-file", accountId];

/**
 * The Transactions of one Account that still need a Category, in the order of
 * its history. Read once each time the list is opened: a row filed since is no
 * longer in the backend's answer, and must not vanish from under the User when
 * they come back to the window. Not kept once the list is left, so that opening
 * it again never starts from the old one.
 */
export function useLeftToFile(id: string) {
  return useQuery({
    queryKey: leftToFileOf(id),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/transactions", {
          params: { query: { status: "uncategorized", account_id: id } },
        }),
      ),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 0,
  });
}

/**
 * The same over every Account of the User, the newest first. Read anew for each
 * look at it: unlike the rows of a page, none of these has to stay in its place.
 */
export function useLeftToFileEverywhere() {
  return useQuery({
    queryKey: [...CONFIRMED, "left-to-file-everywhere"],
    queryFn: () =>
      unwrap(api.GET("/api/v1/transactions", { params: { query: { status: "uncategorized" } } })),
    gcTime: 0,
  });
}

const LEFT_TO_FILE_COUNTS = ["left-to-file-counts"];

/**
 * How many Transactions each Account has left to file, by its id. A query of
 * its own for the same reasons as the Balances, and apart from them: filing a
 * row changes no Balance.
 */
export function useLeftToFileCounts() {
  return useQuery({
    queryKey: LEFT_TO_FILE_COUNTS,
    queryFn: () => unwrap(api.GET("/api/v1/accounts/left-to-file")),
    select: (counts) => new Map(counts.map((each) => [each.account_id, each.count])),
  });
}

/**
 * Reads again, and drops an answer that is still on its way: it was asked for
 * before the change. Invalidating alone would wait for it when it is the first.
 */
export async function readAgain(queryClient: QueryClient, queryKey: string[]) {
  await queryClient.cancelQueries({ queryKey });
  await queryClient.invalidateQueries({ queryKey });
}

/**
 * For every write that can change what is left to file: a Transaction filed,
 * the confirmed history changed, a transfer's type moved by an Alias. The counts
 * are read again, and the Statistics, which the same writes change. A list that is open keeps its rows, the filed ones
 * included, until it is opened again.
 */
export function refreshLeftToFile(queryClient: QueryClient) {
  // Not awaited by its callers: a write is done without waiting for the counts.
  void readAgain(queryClient, LEFT_TO_FILE_COUNTS);
  void refreshStatistics(queryClient);
}

/** Changes the lists under a key where they stand, without reading them again. */
function changeLists<T>(queryClient: QueryClient, queryKey: string[], change: (list: T[]) => T[]) {
  queryClient.setQueriesData<T[]>({ queryKey }, (list) => list && change(list));
  if (queryClient.isFetching({ queryKey }) > 0) {
    // It was asked for before the change was saved, and would take it back.
    void readAgain(queryClient, queryKey);
  }
}

/**
 * Changes rows of an Account where they stand, in its history, in the list
 * of what is left to file and in that of what a figure is made of, for a write
 * whose answer says how they read now. The lists are not read again: the one is
 * long, and the others would lose the rows. The counts are `refreshLeftToFile`'s.
 */
export function changeRows(
  queryClient: QueryClient,
  accountId: string,
  change: (row: Schemas["TransactionResponse"]) => Schemas["TransactionResponse"],
) {
  for (const queryKey of [historyOf(accountId), leftToFileOf(accountId)]) {
    changeLists<Schemas["TransactionResponse"]>(queryClient, queryKey, (rows) => rows.map(change));
  }
  changeEntries(queryClient, (entry) => ({ ...entry, transaction: change(entry.transaction) }));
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

/**
 * The one write to a saved Transaction: its Category, its Note or the
 * months it covers. The answer
 * is the whole row as it was then, so only what was sent is taken from it: a
 * split has an answer of its own, and may have changed the rest meanwhile.
 */
export function useUpdateTransaction(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    // One at a time for a Transaction: an earlier answer arriving last would
    // take the later change back.
    scope: { id: `transaction ${id}` },
    // Without a connection it fails at once. By default it would wait for one,
    // and the page would show as chosen what a closed tab loses.
    networkMode: "always",
    mutationFn: (body: Pick<Schemas["TransactionUpdate"], "category_id" | "note" | "spread">) =>
      unwrap(
        api.PATCH("/api/v1/transactions/{transaction_id}", {
          params: { path: { transaction_id: id } },
          body,
        }),
      ),
    onSuccess: (saved, sent) => {
      const { note, category_id, status, spread } = saved;
      const change = {
        ...("note" in sent && { note }),
        ...("spread" in sent && { spread }),
        // A cleared Category takes the months covered with it.
        ...("category_id" in sent && { category_id, status, spread }),
      };
      changeRows(queryClient, saved.account_id, (row) =>
        row.id === saved.id ? { ...row, ...change } : row,
      );
      refreshLeftToFile(queryClient);
    },
  });
}

/**
 * For a write that changes the confirmed history. The old figures are dropped,
 * not shown until the new ones come: a page opened next must not present them.
 */
export function forgetConfirmed(queryClient: QueryClient) {
  // Not awaited by its callers: a write is done without waiting for the sums.
  void queryClient.resetQueries({ queryKey: CONFIRMED });
  refreshLeftToFile(queryClient);
}

/** The supported banks and what an Account at each can be. */
export function useInstitutions() {
  return useQuery({
    queryKey: ["institutions"],
    queryFn: () => unwrap(api.GET("/api/v1/institutions")),
    // Changes only with a deploy of the backend.
    staleTime: Number.POSITIVE_INFINITY,
  });
}

/** For a write that adds or removes transfers, or changes which are external. */
export const TRANSFER_NAMES = ["transfer-names"];

/** The names external transfers carry: one Batch's own, with its own counts, or, for null, all. */
export function useTransferNames(batchId: string | null) {
  return useQuery({
    queryKey: [...TRANSFER_NAMES, batchId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/accounts/aliases/names", { params: { query: { batch_id: batchId } } }),
      ),
  });
}

/** Says that a name is not one of the User's Accounts (an Outside Name), or takes that back. */
export function useMarkName() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["OutsideNameUpdate"]) =>
      unwrap(api.PUT("/api/v1/accounts/aliases/names", { body })),
    onSettled: () => queryClient.invalidateQueries({ queryKey: TRANSFER_NAMES }),
  });
}

const ALIAS_PREVIEWS = ["alias-preview"];

/**
 * What saving these Aliases would do to the transfers already saved. Asked
 * again for each new list, and only ever the answer for that very list: while
 * it is on its way there is none, not the previous one.
 */
export function useAliasPreview(
  accountId: string | null,
  aliases: string[],
  { enabled }: { enabled: boolean },
) {
  return useQuery({
    queryKey: [...ALIAS_PREVIEWS, accountId, aliases],
    queryFn: () =>
      unwrap(
        api.POST("/api/v1/accounts/aliases/preview", {
          body: { account_id: accountId, aliases },
        }),
      ),
    enabled,
    // Not kept for a list that comes back: transfers may have been filed since.
    gcTime: 0,
    // The form waits for the answer, and offers to ask again itself.
    retry: false,
  });
}

/**
 * A write to the Accounts. It settles once the list is read again, and the
 * names not yet claimed with it, so whatever closes on success closes over
 * lists that already show the change. A refusal reads them again too: what it
 * was decided on may be old.
 * The Balances follow in their own time: a new Account has one to read. So do
 * the histories, what is left to file and the Batches: a change of Aliases
 * moves the type of their rows.
 */
function useAccountWrite<V>(mutationFn: (variables: V) => Promise<unknown>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: (_data, error) => {
      void queryClient.invalidateQueries({ queryKey: CONFIRMED });
      refreshLeftToFile(queryClient);
      void queryClient.invalidateQueries({ queryKey: BATCHES });
      if (error) {
        // Refused over what the preview may not have shown yet.
        void queryClient.invalidateQueries({ queryKey: ALIAS_PREVIEWS });
      }
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: ACCOUNTS }),
        queryClient.invalidateQueries({ queryKey: TRANSFER_NAMES }),
      ]);
    },
  });
}

export function useCreateAccount() {
  return useAccountWrite((body: Schemas["AccountCreate"]) =>
    unwrap(api.POST("/api/v1/accounts", { body })),
  );
}

type AccountEdit = Partial<Schemas["AccountUpdate"]> & { id: string };

function editAccount({ id, ...edit }: AccountEdit) {
  return unwrap(
    api.PATCH("/api/v1/accounts/{account_id}", {
      params: { path: { account_id: id } },
      // The generated type wants an answer; only a change of Aliases has one.
      body: { clear_categories: false, ...edit },
    }),
  );
}

export function useUpdateAccount() {
  return useAccountWrite(editAccount);
}

/**
 * Puts an Account before another, or last. Only the order of the list changes,
 * and with it the currency the Statistics start with: the first Account's.
 */
export function usePlaceAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: Schemas["Place"] & { id: string }) =>
      unwrap(
        api.PUT("/api/v1/accounts/{account_id}/place", {
          params: { path: { account_id: id } },
          body,
        }),
      ),
    onSettled: () => {
      void refreshStatistics(queryClient);
      return queryClient.invalidateQueries({ queryKey: ACCOUNTS });
    },
  });
}

/**
 * Adds one name to the Aliases an Account has. The API takes the whole list,
 * and the one on the page may be old: sent back, it would drop a name added in
 * another tab since. So the list is read right before it is written.
 */
export function useAddAlias() {
  return useAccountWrite(
    async ({ id, alias, ...agreement }: AliasAgreement & { id: string; alias: string }) => {
      const accounts = await unwrap(api.GET("/api/v1/accounts"));
      const saved = accounts.find((each) => each.id === id)?.aliases ?? [];
      return editAccount({ id, aliases: [...saved, alias], ...agreement });
    },
  );
}

export function useDeleteAccount() {
  return useAccountWrite((id: string) =>
    unwrap(api.DELETE("/api/v1/accounts/{account_id}", { params: { path: { account_id: id } } })),
  );
}
