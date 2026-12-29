import { Badge, Center, Group, Loader, Stack, Table, Text, Title } from "@mantine/core";
import type { Schemas } from "../../api";
import { useFormat, useMessages } from "../../i18n";
import type { Account } from "../accounts/queries";
import { LoadFailed } from "../LoadFailed";
import { Paged } from "../Paged";
import { WIDE, whole } from "../tables";
import { type Batch, type BatchRow, useBatchRows } from "./queries";

const PAGE_SIZE = 25;

interface BatchRowsProps {
  batch: Batch;
  currency: Account["currency"];
}

/** The Transactions the Batch adds or updates, in the order of its file. */
export function BatchRows({ batch, currency }: BatchRowsProps) {
  const { batchRows: text } = useMessages();
  const rows = useBatchRows(batch.batch_id);

  return (
    <Stack gap="sm">
      <Title order={3}>{text.title}</Title>
      {rows.data === undefined ? (
        rows.error ? (
          <LoadFailed
            title={text.loadFailed}
            error={rows.error}
            retrying={rows.isFetching}
            onRetry={() => rows.refetch()}
          />
        ) : (
          <Center py="xl">
            <Loader />
          </Center>
        )
      ) : rows.data.length === 0 ? (
        <Text>{isAllKnown(batch.report) ? text.allKnown : text.noneAdded}</Text>
      ) : (
        <Paged items={rows.data} size={PAGE_SIZE}>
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
                  <Row key={row.id} row={row} currency={currency} />
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Paged>
      )}
    </Stack>
  );
}

/** Nothing was added because the Account already holds every row of the file. */
function isAllKnown(report: Schemas["UploadReport"] | null | undefined): boolean {
  return report != null && report.counters.duplicates === report.counters.total_rows;
}

function Row({ row, currency }: { row: BatchRow; currency: Account["currency"] }) {
  const { batchRows: text, transactionTypes, bankStates } = useMessages();
  const format = useFormat();
  const day = format.day(row.completed_date);
  const type = transactionTypes[row.transaction_type];
  return (
    <Table.Tr>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {row.row_number}
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {day}
      </Table.Td>
      <Table.Td>
        <Group gap="xs">
          <Text size="sm">{row.merchant}</Text>
          {row.bank_state !== "settled" && (
            <Badge size="sm" variant="light" color="gray" miw="max-content">
              {bankStates[row.bank_state]}
            </Badge>
          )}
          {row.was_pending && (
            <Badge size="sm" variant="light" miw="max-content">
              {text.wasPending}
            </Badge>
          )}
        </Group>
        <Text size="xs" c="dimmed" hiddenFrom={WIDE}>
          {[row.row_number !== null && text.rowNumber(row.row_number), day, type]
            .filter(Boolean)
            .join(" · ")}
        </Text>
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
