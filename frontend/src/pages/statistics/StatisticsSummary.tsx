import { Badge, Group, Stack, Text } from "@mantine/core";
import { useFormat, useMessages } from "../../i18n";
import { Figure } from "../uploads/Figure";
import { isNothing, type Kind, type OpenFigure } from "./cells";
import { FigureButton } from "./FigureButton";
import type { Statistics } from "./queries";

/** What the period comes to: what came in, what went out and what is left of it. */
export function StatisticsSummary({
  statistics,
  onOpen,
}: {
  statistics: Statistics;
  onOpen: OpenFigure;
}) {
  const { statistics: text } = useMessages();
  const format = useFormat();
  const { currency, income, spending, savings, what_is_left: left } = statistics;
  const totals = [income.total, spending.total, savings.total];
  if (currency === null || totals.every((each) => each === null)) {
    return null;
  }
  /**
   * The total of a Kind, which stands for a list, as what is left does not.
   * Nothing for one that is not known yet: past the statements another can be.
   */
  const total = (kind: Kind, name: string) => {
    const amount = statistics[kind].total;
    if (amount === null) {
      return null;
    }
    const value = format.money(amount, currency);
    return (
      <Figure
        label={name}
        value={
          isNothing(amount) ? (
            value
          ) : (
            <FigureButton onOpen={(button) => onOpen({ row: "kind", kind }, name, null, button)}>
              {value}
            </FigureButton>
          )
        }
      />
    );
  };
  return (
    <Stack gap="xs">
      <Group gap="xl" align="flex-start" style={{ rowGap: "var(--mantine-spacing-xs)" }}>
        {total("income", text.income)}
        {total("spending", text.spending)}
        {left.net_income !== null && (
          <Figure label={text.netIncome} value={format.money(left.net_income, currency)} />
        )}
        {left.savings_rate !== null && (
          <Figure label={text.savingsRate} value={format.share(left.savings_rate)} />
        )}
        {savings.groups.length > 0 && total("savings", text.putAside)}
      </Group>
      {left.from_earlier_money !== null && (
        <Text size="sm">{text.fromEarlier(format.money(left.from_earlier_money, currency))}</Text>
      )}
      {left.provisional && (
        <Group gap="xs">
          <Badge color="yellow" variant="light">
            {text.provisional}
          </Badge>
          <Text size="sm">{text.provisionalWhy}</Text>
        </Group>
      )}
    </Stack>
  );
}
