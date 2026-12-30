import { Center, Loader, Stack, Text, Title } from "@mantine/core";
import type { Schemas } from "../../api";
import { useMessages } from "../../i18n";
import type { Account } from "../accounts/queries";
import { LoadFailed } from "../LoadFailed";
import { TransactionTable } from "../TransactionTable";
import { type Batch, useBatchRows } from "./queries";

interface BatchRowsProps {
  batch: Batch;
  currency: Account["currency"];
}

/** The Transactions the Batch adds or updates, the last booked first. */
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
        <TransactionTable rows={rows.data} currency={currency} statement />
      )}
    </Stack>
  );
}

/** Nothing was added because the Account already holds every row of the file. */
function isAllKnown(report: Schemas["UploadReport"] | null | undefined): boolean {
  return report != null && report.counters.duplicates === report.counters.total_rows;
}
