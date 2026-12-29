import { Alert, SimpleGrid, Stack, Text, Title } from "@mantine/core";
import type { Schemas } from "../../api";
import { useFormat, useMessages } from "../../i18n";
import { Figure } from "./Figure";

interface DraftBalanceProps {
  balance: Schemas["DraftBalance"];
  currency: Schemas["Currency"];
}

/**
 * The Booked Balance with the Draft in it, beside the bank's own when it gives
 * one for the same rows, and the first row where the two part. Both count settled money
 * only: the Available Balance would differ by every pending payment.
 */
export function DraftBalance({ balance, currency }: DraftBalanceProps) {
  const { draft: text } = useMessages();
  const format = useFormat();
  const { reported_booked: reported, booked_difference: difference, divergence } = balance;

  return (
    <Stack gap="sm">
      <Title order={3}>{text.balance}</Title>
      <SimpleGrid cols={{ base: 1, xs: 3 }} spacing="sm">
        <Figure label={text.calculated} value={format.money(balance.booked, currency)} />
        {typeof reported === "string" && (
          <Figure label={text.reported} value={format.money(reported, currency)} />
        )}
        {typeof difference === "string" && (
          <Figure
            label={text.difference}
            value={format.difference(difference, currency)}
            color={Number(difference) === 0 ? "green" : "red"}
          />
        )}
      </SimpleGrid>
      <Text size="sm" c="dimmed">
        {typeof reported === "string" ? text.settledOnly : text.noBankFigure}
      </Text>
      {divergence && (
        <Alert
          color="yellow"
          title={
            typeof divergence.row_number === "number"
              ? text.divergedAtRow(divergence.row_number)
              : text.divergedEarlier
          }
        >
          <Text size="sm" fw={600}>
            {divergence.merchant}, {format.day(divergence.completed_date)},{" "}
            {format.money(divergence.amount, currency)}
          </Text>
          <Text size="sm">
            {text.divergedFigures(
              format.money(divergence.computed, currency),
              format.money(divergence.reported, currency),
            )}
          </Text>
        </Alert>
      )}
    </Stack>
  );
}
