import { Badge, Group, Stack, Text } from "@mantine/core";
import { useFormat, useMessages } from "../../i18n";
import { Figure } from "../uploads/Figure";
import type { Statistics } from "./queries";

/** What the period comes to: what came in, what went out and what is left of it. */
export function StatisticsSummary({ statistics }: { statistics: Statistics }) {
  const { statistics: text } = useMessages();
  const format = useFormat();
  const { currency, income, spending, savings, what_is_left: left } = statistics;
  if (
    currency === null ||
    income.total === null ||
    spending.total === null ||
    savings.total === null ||
    left.net_income === null
  ) {
    return null;
  }
  return (
    <Stack gap="xs">
      <Group gap="xl" align="flex-start" style={{ rowGap: "var(--mantine-spacing-xs)" }}>
        <Figure label={text.income} value={format.money(income.total, currency)} />
        <Figure label={text.spending} value={format.money(spending.total, currency)} />
        <Figure label={text.netIncome} value={format.money(left.net_income, currency)} />
        {left.savings_rate !== null && (
          <Figure label={text.savingsRate} value={format.share(left.savings_rate)} />
        )}
        {savings.groups.length > 0 && (
          <Figure label={text.putAside} value={format.money(savings.total, currency)} />
        )}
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
