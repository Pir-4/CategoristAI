import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, type Schemas, unwrap } from "../../api";
import { STATISTICS } from "./refresh";
import type { StatisticsView } from "./view";

export type Statistics = Schemas["StatisticsResponse"];
export type Column = Schemas["ColumnResponse"];
export type Line = Schemas["LineResponse"];
export type Comparison = Schemas["ComparisonResponse"];
export type KindLines = Schemas["KindLinesResponse"];

/**
 * The figures of one period. While a choice is being answered the previous ones
 * stay on screen: `isPlaceholderData` says so.
 */
export function useStatistics(view: StatisticsView) {
  return useQuery({
    queryKey: [...STATISTICS, "period", view],
    queryFn: () => unwrap(api.GET("/api/v1/statistics", { params: { query: view } })),
    placeholderData: keepPreviousData,
  });
}

/** The month in view beside a Typical Month. A query of its own, so that its failure is too. */
export function useComparison({ scale: _, ...query }: StatisticsView) {
  return useQuery({
    queryKey: [...STATISTICS, "comparison", query],
    queryFn: () => unwrap(api.GET("/api/v1/statistics/comparison", { params: { query } })),
    placeholderData: keepPreviousData,
  });
}
