import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Schemas, unwrap } from "../../api";

export type Account = Schemas["AccountResponse"];
export type Institution = Schemas["InstitutionResponse"];

const ACCOUNTS = ["accounts"];

/** Every Account of the User, closed ones included, in the backend's order. */
export function useAccounts() {
  return useQuery({
    queryKey: ACCOUNTS,
    queryFn: () => unwrap(api.GET("/api/v1/accounts")),
  });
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

/**
 * A write to the Accounts. It settles once the list is read again, so
 * whatever closes on success closes over a list that already shows the
 * change. A refusal reads it again too: the list it was decided on may be old.
 */
function useAccountWrite<V>(mutationFn: (variables: V) => Promise<unknown>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: () => queryClient.invalidateQueries({ queryKey: ACCOUNTS }),
  });
}

export function useCreateAccount() {
  return useAccountWrite((body: Schemas["AccountCreate"]) =>
    unwrap(api.POST("/api/v1/accounts", { body })),
  );
}

export function useUpdateAccount() {
  return useAccountWrite(({ id, ...body }: Schemas["AccountUpdate"] & { id: string }) =>
    unwrap(
      api.PATCH("/api/v1/accounts/{account_id}", { params: { path: { account_id: id } }, body }),
    ),
  );
}

export function useDeleteAccount() {
  return useAccountWrite((id: string) =>
    unwrap(api.DELETE("/api/v1/accounts/{account_id}", { params: { path: { account_id: id } } })),
  );
}
