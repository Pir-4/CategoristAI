import { Badge, Table, Text } from "@mantine/core";
import type { Schemas } from "../../api";
import { useFormat, useMessages } from "../../i18n";
import { Paged } from "../Paged";
import { PAGE_SIZE, WIDE, whole } from "../tables";
import { AmountCell, Description } from "../transactionCells";

type BatchRow = Schemas["BatchTransactionResponse"];

interface StatementTableProps {
  rows: BatchRow[];
  currency: Schemas["Currency"];
}

/**
 * The rows of one statement, to be read against it: each says where in its
 * file it is, and the day the bank booked it.
 */
export function StatementTable({ rows, currency }: StatementTableProps) {
  const { transactionTable: text } = useMessages();
  return (
    <Paged items={rows} size={PAGE_SIZE}>
      {(visible) => (
        <Table>
          <Table.Thead style={whole}>
            <Table.Tr>
              <Table.Th visibleFrom={WIDE}>{text.row}</Table.Th>
              <Table.Th visibleFrom={WIDE}>{text.date}</Table.Th>
              <Table.Th>{text.description}</Table.Th>
              <Table.Th visibleFrom={WIDE}>{text.type}</Table.Th>
              <Table.Th ta="right">{text.amount}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {visible.map((row) => (
              <StatementRow key={row.id} row={row} currency={currency} />
            ))}
          </Table.Tbody>
        </Table>
      )}
    </Paged>
  );
}

function StatementRow({ row, currency }: { row: BatchRow; currency: Schemas["Currency"] }) {
  const { transactionTable: text, transactionTypes } = useMessages();
  const format = useFormat();
  const date = format.day(row.completed_date);
  const type = transactionTypes[row.transaction_type];
  return (
    <Table.Tr>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {row.row_number}
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {date}
      </Table.Td>
      <Table.Td>
        <Description
          row={row}
          folded={[row.row_number === null ? null : text.rowNumber(row.row_number), date, type]}
          badge={
            row.was_pending && (
              <Badge size="sm" variant="light" miw="max-content">
                {text.wasPending}
              </Badge>
            )
          }
        />
        {row.pending_merchant && (
          <Text size="xs" c="dimmed">
            {text.nameBefore(row.pending_merchant)}
          </Text>
        )}
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {type}
      </Table.Td>
      <AmountCell row={row} currency={currency} />
    </Table.Tr>
  );
}
