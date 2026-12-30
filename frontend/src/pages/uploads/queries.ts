import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Schemas, unwrap } from "../../api";
import { ACCOUNTS, BATCHES, forgetConfirmed, TRANSFER_NAMES } from "../accounts/queries";

export type Batch = Schemas["BatchResponse"];
export type Reconciliation = Schemas["ReconciliationResponse"];
export type MissingPayment = Schemas["MissingPaymentResponse"];

const batchKey = (id: string) => [...BATCHES, id];

/** One Upload Batch: a Draft, or one already confirmed. */
export function useBatch(id: string) {
  return useQuery({
    queryKey: batchKey(id),
    queryFn: () =>
      unwrap(api.GET("/api/v1/uploads/{batch_id}", { params: { path: { batch_id: id } } })),
    // Not kept once the page is left: a Draft discarded or confirmed since
    // would show for a moment as if it were still open.
    gcTime: 0,
  });
}

/**
 * The Transactions of one Batch, the newest first, or only those a caller
 * wants of them. Under the Batch's key: read again with it.
 */
export function useBatchRows(
  id: string,
  wanted: (row: Schemas["BatchTransactionResponse"]) => boolean = () => true,
) {
  return useQuery({
    queryKey: [...batchKey(id), "transactions"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/uploads/{batch_id}/transactions", { params: { path: { batch_id: id } } }),
      ),
    select: (rows) => rows.filter(wanted),
  });
}

/** The Transactions its file repeats: the Account held them already. */
export function useKnownRows(id: string) {
  return useQuery({
    queryKey: [...batchKey(id), "known-transactions"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/uploads/{batch_id}/known-transactions", {
          params: { path: { batch_id: id } },
        }),
      ),
  });
}

/** The pending payments its file should have and does not. None once it is confirmed. */
export function useMissingPayments(id: string) {
  return useQuery({
    queryKey: [...batchKey(id), "missing-payments"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/uploads/{batch_id}/missing-payments", {
          params: { path: { batch_id: id } },
        }),
      ),
  });
}

/**
 * Says what became of one. Pending until the Draft is read again: its Balance
 * counts the answer, and what one payment is, another cannot be. After a
 * refusal too, as it means the page is behind.
 */
export function useAnswerMissingPayment(batchId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ paymentId, ...body }: Schemas["AnswerMissingPayment"] & { paymentId: string }) =>
      unwrap(
        api.PUT("/api/v1/uploads/{batch_id}/missing-payments/{transaction_id}", {
          params: { path: { batch_id: batchId, transaction_id: paymentId } },
          body,
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: batchKey(batchId) }),
  });
}

/**
 * Sends a statement to an Account, where it becomes its Draft. The Accounts
 * are read again after a refusal too: it may be about a Draft or a closing
 * the list did not know of.
 */
export function useUploadStatement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ accountId, file }: { accountId: string; file: File }) =>
      unwrap(
        api.POST("/api/v1/uploads", {
          params: { query: { account_id: accountId } },
          // OpenAPI has no type for a file, so the generated one is `string`.
          body: { upload_file: file as unknown as string },
          bodySerializer: ({ upload_file }) => {
            const form = new FormData();
            form.append("upload_file", upload_file);
            return form;
          },
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: TRANSFER_NAMES });
      return queryClient.invalidateQueries({ queryKey: ACCOUNTS });
    },
  });
}

/**
 * Ends a Draft one way or the other. A refusal means it was confirmed or
 * discarded elsewhere: reading it again makes its page say which. After a
 * success the page is left, and a Batch is read again whenever it is opened.
 */
function useDraftEnd<V extends { id: string }, R>(mutationFn: (variables: V) => Promise<R>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: (_data, error, { id }) => {
      // After a refusal too: the Draft may have been confirmed elsewhere.
      forgetConfirmed(queryClient);
      // A discarded Draft takes its transfers with it. Read when next shown:
      // this page still asks about the Draft, which may be gone.
      void queryClient.invalidateQueries({ queryKey: TRANSFER_NAMES, refetchType: "none" });
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: ACCOUNTS }),
        error && queryClient.invalidateQueries({ queryKey: batchKey(id) }),
      ]);
    },
  });
}

/** Makes a Draft history, with the figure the User's banking app shows. */
export function useConfirmDraft() {
  return useDraftEnd(({ id, ...body }: Schemas["ConfirmBatchRequest"] & { id: string }) =>
    unwrap(
      api.POST("/api/v1/uploads/{batch_id}/confirm", { params: { path: { batch_id: id } }, body }),
    ),
  );
}

/** Throws a Draft away. */
export function useDiscardDraft() {
  return useDraftEnd(({ id }: { id: string }) =>
    unwrap(api.DELETE("/api/v1/uploads/{batch_id}", { params: { path: { batch_id: id } } })),
  );
}
