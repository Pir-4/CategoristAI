import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Schemas, unwrap } from "../../api";

export type Category = Schemas["CategoryResponse"];

const CATEGORIES = ["categories"];

/**
 * Every Category of the User by name, archived ones included: a Transaction
 * filed under one before it was archived still has to show its name. Whoever
 * offers Categories to choose from leaves out those that are not `is_active`.
 */
export function useCategories() {
  return useQuery({
    queryKey: CATEGORIES,
    queryFn: () =>
      unwrap(api.GET("/api/v1/categories", { params: { query: { include_archived: true } } })),
  });
}

/**
 * A write to the Categories. It settles once the list is read again, so
 * whatever closes on success closes over a list that shows the change. A
 * refusal reads it again too: a name is refused over a Category the list may
 * not have yet.
 */
function useCategoryWrite<V>(mutationFn: (variables: V) => Promise<Category>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: () => queryClient.invalidateQueries({ queryKey: CATEGORIES }),
  });
}

export function useCreateCategory() {
  return useCategoryWrite((body: Schemas["CategoryCreate"]) =>
    unwrap(api.POST("/api/v1/categories", { body })),
  );
}

/** Renames, describes, archives (`is_active: false`) or brings back a Category. */
export function useUpdateCategory() {
  return useCategoryWrite(({ id, ...body }: Schemas["CategoryUpdate"] & { id: string }) =>
    unwrap(
      api.PATCH("/api/v1/categories/{category_id}", {
        params: { path: { category_id: id } },
        body,
      }),
    ),
  );
}
