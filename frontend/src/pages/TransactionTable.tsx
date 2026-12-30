import { Badge, Group, Table, Text } from "@mantine/core";
import type { Schemas } from "../api";
import { useFormat, useMessages } from "../i18n";
import { TransactionNote } from "./accounts/TransactionNote";
import { Paged } from "./Paged";
import { WIDE, whole } from "./tables";

const PAGE_SIZE = 25;

type Transaction = Schemas["TransactionResponse"];
type BatchRow = Schemas["BatchTransactionResponse"];

/**
 * The rows of one statement are read against it: each says where in its file it
 * is, and the day the bank booked it. An Account's history shows when each
 * payment was made, its Purchase Day, and the User's Note on it.
 */
type TransactionTableProps = { currency: Schemas["Currency"] } & (
  | { rows: BatchRow[]; statement: true }
  | { rows: Transaction[]; statement?: false }
);

/** Transactions of one Account, in the order given, a page at a time. */
export function TransactionTable({ rows, currency, statement = false }: TransactionTableProps) {
  const { transactionTable: text } = useMessages();
  return (
    <Paged<Transaction | BatchRow> items={rows} size={PAGE_SIZE}>
      {(visible) => (
        <Table>
          <Table.Thead style={whole}>
            <Table.Tr>
              {statement && <Table.Th visibleFrom={WIDE}>{text.row}</Table.Th>}
              <Table.Th visibleFrom={WIDE}>{text.date}</Table.Th>
              <Table.Th>{text.description}</Table.Th>
              <Table.Th visibleFrom={WIDE}>{text.type}</Table.Th>
              <Table.Th ta="right">{text.amount}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {visible.map((row) => (
              <Row key={row.id} row={row} currency={currency} statement={statement} />
            ))}
          </Table.Tbody>
        </Table>
      )}
    </Paged>
  );
}

interface RowProps {
  row: Transaction | BatchRow;
  currency: Schemas["Currency"];
  statement: boolean;
}

function Row({ row, currency, statement }: RowProps) {
  const { transactionTable: text, transactionTypes, bankStates } = useMessages();
  const format = useFormat();
  const date = statement ? format.day(row.completed_date) : format.moment(row.start_date);
  const type = transactionTypes[row.transaction_type];
  const position = "row_number" in row ? row.row_number : null;
  return (
    <Table.Tr>
      {statement && (
        <Table.Td visibleFrom={WIDE} style={whole}>
          {position}
        </Table.Td>
      )}
      <Table.Td visibleFrom={WIDE} style={whole}>
        {date}
      </Table.Td>
      <Table.Td>
        <Group gap="xs">
          <Text size="sm">{row.merchant}</Text>
          {row.bank_state !== "settled" && (
            <Badge size="sm" variant="light" color="gray" miw="max-content">
              {bankStates[row.bank_state]}
            </Badge>
          )}
          {"was_pending" in row && row.was_pending && (
            <Badge size="sm" variant="light" miw="max-content">
              {text.wasPending}
            </Badge>
          )}
        </Group>
        <Text size="xs" c="dimmed" hiddenFrom={WIDE}>
          {[position !== null && text.rowNumber(position), date, type].filter(Boolean).join(" · ")}
        </Text>
        {!statement && <TransactionNote transaction={row} />}
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {type}
      </Table.Td>
      <Table.Td ta="right" style={whole}>
        {format.money(row.amount, currency)}
        {Number(row.fee) !== 0 && (
          <Text size="xs" c="dimmed">
            {text.fee(format.money(row.fee, currency))}
          </Text>
        )}
      </Table.Td>
    </Table.Tr>
  );
}
