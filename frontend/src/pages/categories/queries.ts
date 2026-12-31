import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Schemas, unwrap } from "../../api";
import { refreshStatistics } from "../statistics/refresh";

export type Category = Schemas["CategoryResponse"];

/** What the money in a Category is (GLOSSARY: Category Kind), the usual one first. */
export const KINDS = ["spending", "income", "savings"] as const satisfies Category["kind"][];

export type CategoryGroup = Schemas["CategoryGroupResponse"];

const CATEGORIES = ["categories"];
/** Under `CATEGORIES`: a write to either refreshes both, as deleting a group changes both. */
const GROUPS = [...CATEGORIES, "groups"];

/**
 * Every Category in the User's order, archived ones included: a Transaction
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

/** Every Category Group in the User's order, those without a Category included. */
export function useCategoryGroups() {
  return useQuery({
    queryKey: GROUPS,
    queryFn: () => unwrap(api.GET("/api/v1/category-groups")),
  });
}

/** Some Categories under one heading; `group` is null for those in none. */
interface Section {
  group: CategoryGroup | null;
  categories: Category[];
}

/**
 * Categories under their groups, the one order they are shown in everywhere:
 * the groups as given, empty ones too, and last the Categories in none. Those
 * are also the ones whose group is not known, so that no Category goes missing.
 */
export function underGroups(categories: Category[], groups: CategoryGroup[]): Section[] {
  const known = new Set(groups.map((group) => group.id));
  return [
    ...groups.map((group) => ({
      group,
      categories: categories.filter((each) => each.group_id === group.id),
    })),
    {
      group: null,
      categories: categories.filter((each) => each.group_id === null || !known.has(each.group_id)),
    },
  ];
}

/**
 * A write to the Categories or their groups. It settles once the list is read again, so
 * whatever closes on success closes over a list that shows the change. A
 * refusal reads it again too: a name is refused over a Category the list may
 * not have yet. The Statistics list the same Categories in the same order, and
 * count each by its Kind; they follow in their own time.
 */
function useCategoryWrite<V, R>(mutationFn: (variables: V) => Promise<R>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: () => {
      void refreshStatistics(queryClient);
      return queryClient.invalidateQueries({ queryKey: CATEGORIES });
    },
  });
}

export function useCreateCategory() {
  return useCategoryWrite((body: Schemas["CategoryCreate"]) =>
    unwrap(api.POST("/api/v1/categories", { body })),
  );
}

/**
 * Renames, describes, archives (`is_active: false`) or brings back a Category,
 * changes its Kind, or puts it into a group and out of it (`group_id: null`).
 */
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

/** Puts a Category into a group and in its place there; null is no group, and last. */
export function usePlaceCategory() {
  return useCategoryWrite(({ id, ...body }: Schemas["CategoryPlace"] & { id: string }) =>
    unwrap(
      api.PUT("/api/v1/categories/{category_id}/place", {
        params: { path: { category_id: id } },
        body,
      }),
    ),
  );
}

export function usePlaceGroup() {
  return useCategoryWrite(({ id, ...body }: Schemas["Place"] & { id: string }) =>
    unwrap(
      api.PUT("/api/v1/category-groups/{group_id}/place", {
        params: { path: { group_id: id } },
        body,
      }),
    ),
  );
}

export function useCreateGroup() {
  return useCategoryWrite((body: Schemas["CategoryGroupCreate"]) =>
    unwrap(api.POST("/api/v1/category-groups", { body })),
  );
}

export function useRenameGroup() {
  return useCategoryWrite(({ id, ...body }: Schemas["CategoryGroupUpdate"] & { id: string }) =>
    unwrap(
      api.PATCH("/api/v1/category-groups/{group_id}", {
        params: { path: { group_id: id } },
        body,
      }),
    ),
  );
}

/** Deletes a group; its Categories stay, without one. */
export function useDeleteGroup() {
  return useCategoryWrite((id: string) =>
    unwrap(
      api.DELETE("/api/v1/category-groups/{group_id}", { params: { path: { group_id: id } } }),
    ),
  );
}
