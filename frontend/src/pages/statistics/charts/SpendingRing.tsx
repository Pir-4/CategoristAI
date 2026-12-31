import { DonutChart } from "@mantine/charts";
import { useFormat } from "../../../i18n";
import type { Part } from "../chartParts";

interface SpendingRingProps {
  /** Those with money spent: a ring has no place for a figure below zero. */
  parts: Part[];
  /** As the backend added it up, refunds and all. */
  total: string;
  currency: string;
  onOpen: (part: Part) => void;
}

export function SpendingRing({ parts, total, currency, onOpen }: SpendingRingProps) {
  const format = useFormat();
  return (
    <DonutChart
      // Floats, but only to draw: what is written comes back to two decimals.
      data={parts.map((part) => ({
        name: part.name,
        value: Number(part.total),
        color: part.colour,
      }))}
      size={220}
      thickness={32}
      strokeWidth={2}
      // From the top and clockwise, in the order of the legend.
      startAngle={90}
      endAngle={-270}
      mx="auto"
      chartLabel={format.money(total, currency)}
      tooltipDataSource="segment"
      valueFormatter={(value) => format.money(String(value), currency)}
      pieProps={{
        onClick: (_, index) => {
          const part = parts[index];
          if (part) {
            onOpen(part);
          }
        },
      }}
      cellProps={{ style: { cursor: parts.some((part) => part.opens) ? "pointer" : "default" } }}
    />
  );
}
