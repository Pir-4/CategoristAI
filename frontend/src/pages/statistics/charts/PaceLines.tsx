import { LineChart } from "@mantine/charts";
import { useFormat } from "../../../i18n";
import type { Comparison } from "../queries";

interface PaceLinesProps {
  pace: Comparison["pace"];
  /** Of the month, and of what it is compared to. */
  names: Record<"spent" | "usual", string>;
  colours: Record<"spent" | "usual", string>;
  currency: string;
}

export function PaceLines({ pace, names, colours, currency }: PaceLinesProps) {
  const format = useFormat();
  return (
    <LineChart
      h={260}
      dataKey="day"
      data={pace.map(({ day, spent, usual }) => ({
        day,
        // Floats, but only to draw: what is written comes back to two decimals.
        spent: Number(spent),
        usual: Number(usual),
      }))}
      series={[
        // The first is drawn behind the other.
        { name: "usual", label: names.usual, color: colours.usual, strokeDasharray: "6 4" },
        { name: "spent", label: names.spent, color: colours.spent },
      ]}
      curveType="linear"
      // On the 1st there is no line yet, only a point.
      withDots={pace.length === 1}
      // The last day is where the lines are read: it needs room for its name.
      lineChartProps={{ margin: { right: 12 } }}
      strokeDasharray="0"
      valueFormatter={(value) => format.money(String(value), currency)}
      xAxisProps={{ tickFormatter: (day: string) => format.daysOfMonth(day, day) }}
      yAxisProps={{ tickFormatter: (value: number) => format.count(value) }}
      tooltipProps={{
        // It is asked for a label before there is a day under the pointer.
        labelFormatter: (day) => (typeof day === "string" ? format.day(day) : null),
      }}
    />
  );
}
