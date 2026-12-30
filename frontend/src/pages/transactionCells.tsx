import { Badge, Group, Table, Text } from "@mantine/core";
import type { ReactNode } from "react";
import type { Schemas } from "../api";
import { useFormat, useMessages } from "../i18n";
import { WIDE, whole } from "./tables";

// What a row of a statement and one of an Account's history have in common.

type Row = Schemas["TransactionResponse"] | Schemas["BatchTransactionResponse"];

interface DescriptionProps {
  row: Row;
  /** What the narrow table has no columns for, in one line. */
  folded: (string | null)[];
  badge?: ReactNode;
}

/** Whom it was to or from, and what the bank says became of it. */
export function Description({ row, folded, badge }: DescriptionProps) {
  const { bankStates } = useMessages();
  return (
    <>
      <Group gap="xs">
        <Text size="sm">{row.merchant}</Text>
        {row.bank_state !== "settled" && (
          <Badge size="sm" variant="light" color="gray" miw="max-content">
            {bankStates[row.bank_state]}
          </Badge>
        )}
        {badge}
      </Group>
      <Text size="xs" c="dimmed" hiddenFrom={WIDE}>
        {folded.filter(Boolean).join(" · ")}
      </Text>
    </>
  );
}

export function AmountCell({ row, currency }: { row: Row; currency: Schemas["Currency"] }) {
  const { transactionTable: text } = useMessages();
  const format = useFormat();
  return (
    <Table.Td ta="right" style={whole}>
      {format.money(row.amount, currency)}
      {Number(row.fee) !== 0 && (
        <Text size="xs" c="dimmed">
          {text.fee(format.money(row.fee, currency))}
        </Text>
      )}
    </Table.Td>
  );
}
