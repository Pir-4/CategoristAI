import { Center, Loader, Stack, Text, Title } from "@mantine/core";
import type { Schemas } from "../../api";
import { useMessages } from "../../i18n";
import type { Account } from "../accounts/queries";
import { LoadFailed } from "../LoadFailed";
import { type Batch, useBatchRows, useKnownRows } from "./queries";
import { StatementTable } from "./StatementTable";

interface BatchRowsProps {
  batch: Batch;
  currency: Account["currency"];
}

/** The Transactions the Batch adds or updates, the last booked first. */
export function BatchRows({ batch, currency }: BatchRowsProps) {
  const { batchRows: text } = useMessages();
  return (
    <Stack gap="sm">
      <Title order={3}>{text.title}</Title>
      <Rows
        read={useBatchRows(batch.batch_id)}
        currency={currency}
        none={isAllKnown(batch.report) ? text.allKnown : text.noneAdded}
      />
    </Stack>
  );
}

/** Of those, the payments that were pending, as the Batch leaves them. */
export function UpdatedRows({ batch, currency }: BatchRowsProps) {
  const read = useBatchRows(batch.batch_id, (row) => row.was_pending);
  return <Rows read={read} currency={currency} none={null} />;
}

/** The Transactions its file repeats, as they are in the Account now. */
export function KnownRows({ batch, currency }: BatchRowsProps) {
  return <Rows read={useKnownRows(batch.batch_id)} currency={currency} none={null} />;
}

interface RowsProps {
  read: ReturnType<typeof useBatchRows>;
  currency: Account["currency"];
  /** What to say when there are none. */
  none: string | null;
}

function Rows({ read, currency, none }: RowsProps) {
  const { batchRows: text } = useMessages();
  if (read.data === undefined) {
    return read.error ? (
      <LoadFailed
        title={text.loadFailed}
        error={read.error}
        retrying={read.isFetching}
        onRetry={() => read.refetch()}
      />
    ) : (
      <Center py="xl">
        <Loader />
      </Center>
    );
  }
  return read.data.length === 0 ? (
    <Text>{none}</Text>
  ) : (
    <StatementTable rows={read.data} currency={currency} />
  );
}

/** Nothing was added because the Account already holds every row of the file. */
function isAllKnown(report: Schemas["UploadReport"] | null | undefined): boolean {
  return report != null && report.counters.duplicates === report.counters.total_rows;
}
