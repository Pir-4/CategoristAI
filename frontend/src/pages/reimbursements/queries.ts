import {
  notifyManager,
  type QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api, type Schemas, unwrap } from "../../api";
import { changeRows, refreshLeftToFile } from "../accounts/queries";
import { readAgain } from "../lists";
import { changeEntries, type StatisticsEntry } from "../statistics/refresh";
import { subtract } from "../uploads/money";

export type Reimbursement = Schemas["ReimbursementResponse"];
export type Purchase = Schemas["PurchaseResponse"];

type Transaction = Schemas["TransactionResponse"];

const REIMBURSEMENTS = ["reimbursements"];

/**
 * Every Reimbursement of the User, with its transfers and purchases. One read
 * for all: each split row of a list says what is left of its own.
 */
export function useReimbursements() {
  return useQuery({
    queryKey: REIMBURSEMENTS,
    queryFn: () => unwrap(api.GET("/api/v1/reimbursements")),
  });
}

/**
 * Puts what a write left behind into the lists already read: `transfers` as
 * they stand now, and the Reimbursements changed the same way. A purchase is
 * no Transaction (ADR-0005): it is in no history and no Balance, so only the
 * rows of the transfers change, and what is left to file. Only where a figure
 * of the Statistics is taken apart is a purchase listed: `changeEntry` is for that.
 */
function show(
  queryClient: QueryClient,
  transfers: Transaction[],
  change: (all: Reimbursement[]) => Reimbursement[],
  changeEntry: (entry: StatisticsEntry) => StatisticsEntry | null,
) {
  // Together, or the panel would for a moment show the one without the other.
  notifyManager.batch(() => {
    // Before the rows: a transfer taken out no longer says which split it was in.
    changeEntries(queryClient, changeEntry);
    queryClient.setQueryData<Reimbursement[]>(REIMBURSEMENTS, (all) => all && change(all));
    for (const accountId of new Set(transfers.map((each) => each.account_id))) {
      changeRows(queryClient, accountId, (row) => {
        const now = transfers.find((each) => each.id === row.id);
        // Only what a split decides: the Note may have been changed since.
        return now ? { ...row, reimbursement_id: now.reimbursement_id, status: now.status } : row;
      });
    }
  });
  if (queryClient.isFetching({ queryKey: REIMBURSEMENTS }) > 0) {
    // It was asked for before the change was saved, and would take it back.
    void readAgain(queryClient, REIMBURSEMENTS);
  }
  refreshLeftToFile(queryClient);
}

/** A transfer as it reads once it is in no Reimbursement: it had no Category there. */
function ordinary(transfer: Transaction): Transaction {
  return { ...transfer, reimbursement_id: null, status: "uncategorized" };
}

/** Shows a Reimbursement as a write left it, with the transfers it no longer has. */
function showSaved(queryClient: QueryClient, saved: Reimbursement, freed: Transaction[] = []) {
  show(
    queryClient,
    [...saved.transfers, ...freed.map(ordinary)],
    (all) => [saved, ...all.filter((each) => each.id !== saved.id)],
    (entry) => {
      if (entry.transaction.reimbursement_id !== saved.id) {
        return entry;
      }
      const [transaction = entry.transaction] = saved.transfers;
      if (entry.purchase === null) {
        return { ...entry, transaction, amount: saved.remainder };
      }
      const purchase = saved.purchases.find((each) => each.id === entry.purchase?.id);
      // Below zero where the figure is of what came in.
      const sign = entry.amount.startsWith("-") ? "-" : "";
      return purchase
        ? {
            ...entry,
            transaction,
            purchase,
            day: purchase.date,
            amount: `${sign}${purchase.amount}`,
          }
        : null;
    },
  );
}

function showDissolved(queryClient: QueryClient, gone: Reimbursement) {
  show(
    queryClient,
    gone.transfers.map(ordinary),
    (all) => all.filter((each) => each.id !== gone.id),
    (entry) => {
      if (entry.transaction.reimbursement_id !== gone.id) {
        return entry;
      }
      const { amount, fee } = entry.transaction;
      // The transfer itself is left to file, all of it, in place of the rest.
      return entry.purchase === null
        ? { ...entry, kind: "transaction", amount: subtract(fee, amount) }
        : null;
    },
  );
}

function dissolve(id: string) {
  return unwrap(
    api.DELETE("/api/v1/reimbursements/{reimbursement_id}", {
      params: { path: { reimbursement_id: id } },
    }),
  );
}

const WRITE = {
  // One at a time: each answer is the whole Reimbursement, and an earlier one
  // arriving last would take the later change back.
  scope: { id: "reimbursements" },
  // Without a connection it fails at once, as filing a Transaction does.
  networkMode: "always",
} as const;

/**
 * A write that answers with the Reimbursement as it now stands, a new one
 * included. `freed` names a transfer that is no longer in the answer.
 */
function useReimbursementWrite<V>(
  mutationFn: (variables: V) => Promise<Reimbursement>,
  freed: (variables: V) => Transaction[] = () => [],
) {
  const queryClient = useQueryClient();
  return useMutation({
    ...WRITE,
    mutationFn,
    onSuccess: (saved, variables) => showSaved(queryClient, saved, freed(variables)),
    // Refused over a split that was changed elsewhere, perhaps.
    onError: () => queryClient.invalidateQueries({ queryKey: REIMBURSEMENTS }),
  });
}

/** Creates the Reimbursement of these transfers together with its first purchase, or not at all. */
export function useCreateReimbursement() {
  return useReimbursementWrite((body: Schemas["ReimbursementCreate"]) =>
    unwrap(api.POST("/api/v1/reimbursements", { body })),
  );
}

interface ToReimbursement {
  reimbursementId: string;
}

/** A second transfer, that made up for what the first fell short of. */
export function useAddTransfer() {
  return useReimbursementWrite(
    ({ reimbursementId, transfer }: { transfer: Transaction } & ToReimbursement) =>
      unwrap(
        api.POST("/api/v1/reimbursements/{reimbursement_id}/transfers", {
          params: { path: { reimbursement_id: reimbursementId } },
          body: { transaction_id: transfer.id },
        }),
      ),
  );
}

export function useRemoveTransfer() {
  return useReimbursementWrite(
    ({ reimbursementId, transfer }: { transfer: Transaction } & ToReimbursement) =>
      unwrap(
        api.DELETE("/api/v1/reimbursements/{reimbursement_id}/transfers/{transaction_id}", {
          params: { path: { reimbursement_id: reimbursementId, transaction_id: transfer.id } },
        }),
      ),
    ({ transfer }) => [transfer],
  );
}

export function useAddPurchase() {
  return useReimbursementWrite(
    ({ reimbursementId, ...body }: Schemas["PurchaseCreate"] & ToReimbursement) =>
      unwrap(
        api.POST("/api/v1/reimbursements/{reimbursement_id}/purchases", {
          params: { path: { reimbursement_id: reimbursementId } },
          body,
        }),
      ),
  );
}

export function useUpdatePurchase() {
  return useReimbursementWrite(
    ({
      reimbursementId,
      id,
      ...body
    }: Schemas["PurchaseUpdate"] & ToReimbursement & { id: string }) =>
      unwrap(
        api.PATCH("/api/v1/reimbursements/{reimbursement_id}/purchases/{purchase_id}", {
          params: { path: { reimbursement_id: reimbursementId, purchase_id: id } },
          body,
        }),
      ),
  );
}

interface DeletePurchase extends ToReimbursement {
  id: string;
  /** The User agreed to several transfers being released with the last purchase. */
  agreed: boolean;
}

/**
 * Deletes a purchase, and the Reimbursement with the last one: without any it
 * would only stand in the way of filing the transfer. Whether it was the last
 * is read from the answer, not from the page: another device may have added one.
 */
export function useDeletePurchase() {
  const queryClient = useQueryClient();
  return useMutation({
    ...WRITE,
    mutationFn: async ({ reimbursementId, id, agreed }: DeletePurchase) => {
      const saved = await unwrap(
        api.DELETE("/api/v1/reimbursements/{reimbursement_id}/purchases/{purchase_id}", {
          params: { path: { reimbursement_id: reimbursementId, purchase_id: id } },
        }),
      );
      const releases = saved.purchases.length === 0 && (agreed || saved.transfers.length === 1);
      // The purchase is gone whatever comes of this: a failure here is no
      // failure to delete it. The panel says what an empty split still blocks.
      const dissolved =
        releases &&
        (await dissolve(saved.id).then(
          () => true,
          () => false,
        ));
      return { saved, dissolved };
    },
    onSuccess: ({ saved, dissolved }) => {
      if (dissolved) {
        showDissolved(queryClient, saved);
        return;
      }
      showSaved(queryClient, saved);
      if (saved.purchases.length === 0) {
        // Undone after all, perhaps, with only the answer lost.
        void queryClient.invalidateQueries({ queryKey: REIMBURSEMENTS });
      }
    },
    onError: () => queryClient.invalidateQueries({ queryKey: REIMBURSEMENTS }),
  });
}

/** Deletes the Reimbursement with its purchases: its transfers are ordinary ones again. */
export function useDissolveReimbursement() {
  const queryClient = useQueryClient();
  return useMutation({
    ...WRITE,
    mutationFn: ({ id }: Reimbursement) => dissolve(id),
    onSuccess: (_nothing, gone) => showDissolved(queryClient, gone),
    onError: () => queryClient.invalidateQueries({ queryKey: REIMBURSEMENTS }),
  });
}
