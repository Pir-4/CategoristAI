import { Box, ColorSwatch, Group, Text } from "@mantine/core";
import { useFormat, useMessages } from "../../i18n";
import { ChartFrame, PaceLines } from "./ChartFrame";
import type { Comparison } from "./queries";

/** No hues: those are the Category Groups'. */
const COLOURS = {
  spent: "var(--mantine-color-text)",
  usual: "var(--mantine-color-dimmed)",
};

/** Whether the month goes faster than usual: in words, and drawn day by day as far as the data goes. */
export function MonthPace({ comparison }: { comparison: Comparison }) {
  const { comparison: text } = useMessages();
  const format = useFormat();
  const { month, currency, through, spending, pace, compared_to: against } = comparison;
  const [other] = comparison.compared_with;
  if (currency === null || !spending || !through || !other || against === "nothing") {
    return null;
  }
  const { difference } = spending;
  const amount = format.unsigned(difference, currency);
  const how =
    Number(difference) === 0
      ? text.pace.same
      : difference.startsWith("-")
        ? text.pace.less(amount)
        : text.pace.more(amount);
  const names = {
    spent: format.month(month.first),
    usual: against === "typical_month" ? text.against.typical_month : format.month(other.first),
  };
  return (
    <>
      <Text fw={600}>
        {through === month.last
          ? text.pace.whole[against](how)
          : text.pace.soFar[against](format.day(through), how)}
      </Text>
      <Group gap="md" role="group" aria-label={text.pace.lines} style={{ rowGap: 4 }}>
        {(["spent", "usual"] as const).map((line) => (
          <Group key={line} gap={6} wrap="nowrap">
            <ColorSwatch color={COLOURS[line]} size={12} withShadow={false} />
            <Text size="sm">{names[line]}</Text>
          </Group>
        ))}
      </Group>
      <ChartFrame height={260}>
        <Box component="figure" m={0} aria-label={text.pace.chart(names.spent)}>
          <PaceLines pace={pace} names={names} colours={COLOURS} currency={currency} />
        </Box>
      </ChartFrame>
    </>
  );
}
