import { BarChart, ChartTooltip } from "@mantine/charts";
import { useFormat } from "../../../i18n";
import type { Part } from "../chartParts";

interface SpendingColumnsProps {
  parts: Part[];
  /** The names of the period's columns, as the table has them. */
  columns: string[];
  currency: string;
  onOpen: (part: Part) => void;
}

export function SpendingColumns({ parts, columns, currency, onOpen }: SpendingColumnsProps) {
  const format = useFormat();
  const money = (value: number) => format.money(String(value), currency);
  const series = parts.map((part) => ({ name: part.key, label: part.name, color: part.colour }));
  return (
    <BarChart
      h={260}
      type="stacked"
      dataKey="column"
      data={columns.map((column, index) => ({
        column,
        // No figure is no column. It is not zero, but both have nothing to draw.
        ...Object.fromEntries(
          parts.flatMap(({ key, figures }) => {
            const figure = figures[index] ?? null;
            return figure === null ? [] : [[key, Number(figure)]];
          }),
        ),
      }))}
      series={series}
      // Refunds go down from zero, not over the purchases.
      barChartProps={{ stackOffset: "sign" }}
      maxBarWidth={32}
      strokeDasharray="0"
      valueFormatter={money}
      yAxisProps={{ tickFormatter: (value: number) => format.count(value) }}
      barProps={({ name }) => {
        const part = parts.find(({ key }) => key === name);
        return {
          // A gap between the parts, as in the ring.
          stroke: "var(--mantine-color-body)",
          strokeOpacity: 1,
          ...(part?.opens && { onClick: () => onOpen(part), style: { cursor: "pointer" } }),
        };
      }}
      tooltipProps={{
        content: ({ label, payload }) => (
          <ChartTooltip
            label={label}
            // Only what this column has: there can be many parts.
            payload={payload.filter(({ value }) => value !== 0)}
            series={series}
            valueFormatter={money}
          />
        ),
      }}
    />
  );
}
