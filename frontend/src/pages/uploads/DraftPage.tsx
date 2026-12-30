import {
  Alert,
  Anchor,
  Badge,
  Button,
  Center,
  EmptyState,
  Group,
  Loader,
  Modal,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { ApiError } from "../../api";
import { useFormat, useMessages } from "../../i18n";
import { type Account, useAccounts } from "../accounts/queries";
import { LoadFailed } from "../LoadFailed";
import { BatchRows } from "./BatchRows";
import { ConfirmDraft } from "./ConfirmDraft";
import { DiscardDraft } from "./DiscardDraft";
import { DraftBalance } from "./DraftBalance";
import { DraftNames } from "./DraftNames";
import { MissingPayments } from "./MissingPayments";
import { type Batch, type Reconciliation, useBatch } from "./queries";
import { RowReport } from "./RowReport";
import { StatementSaved } from "./StatementSaved";

/** No such Batch: unknown, discarded, another User's, or not an id at all. */
function isMissing(error: Error | null): boolean {
  const code = error instanceof ApiError ? error.envelope?.code : undefined;
  return code === "batch_not_found" || code === "request_validation_failed";
}

/** One uploaded statement, at an address of its own. */
export function DraftPage() {
  const { batchId = "" } = useParams();
  const { draft: text } = useMessages();
  const batch = useBatch(batchId);
  const accounts = useAccounts();
  const [record, setRecord] = useState<Reconciliation | null>(null);

  // Before the data: a Draft discarded in another tab is still in hand here
  // when reading it again finds it gone.
  if (isMissing(batch.error)) {
    return (
      <EmptyState py="xl" title={text.missing} description={text.missingWhy}>
        <EmptyState.Actions>
          <Button component={Link} to="/accounts">
            {text.toAccounts}
          </Button>
        </EmptyState.Actions>
      </EmptyState>
    );
  }

  const account = accounts.data?.find((each) => each.id === batch.data?.account_id);
  if (batch.data === undefined || account === undefined) {
    const error = batch.error ?? accounts.error;
    return error ? (
      <LoadFailed
        title={text.loadFailed}
        error={error}
        retrying={batch.isFetching || accounts.isFetching}
        onRetry={() => {
          batch.refetch();
          accounts.refetch();
        }}
      />
    ) : (
      <Center py="xl">
        <Loader />
      </Center>
    );
  }

  // Confirmed just now, on this page, and not another Batch opened in its place.
  if (record?.batch_id === batchId) {
    return <StatementSaved record={record} account={account} />;
  }

  const isDraft = batch.data.status === "draft";
  return (
    // A file's name is one long word: it breaks rather than widen the page.
    <Stack gap="xl" style={{ overflowWrap: "anywhere" }}>
      <BatchHeader batch={batch.data} account={account} />
      {!isDraft && (
        <Alert color="green" title={text.confirmed}>
          {text.confirmedWhy}
        </Alert>
      )}
      <RowReport batch={batch.data} currency={account.currency} />
      {isDraft && <MissingPayments batch={batch.data} currency={account.currency} />}
      {isDraft && <DraftBalance balance={batch.data.balance} currency={account.currency} />}
      {isDraft && <DraftNames batch={batch.data} accounts={accounts.data ?? []} />}
      <BatchRows batch={batch.data} currency={account.currency} />
      {isDraft && <DraftDecision batch={batch.data} account={account} onConfirmed={setRecord} />}
    </Stack>
  );
}

interface BatchProps {
  batch: Batch;
  account: Account;
}

/** Whose statement, which file, which days: large, so that a file that belongs elsewhere is noticed. */
function BatchHeader({ batch, account }: BatchProps) {
  const { accounts: labels, draft: text } = useMessages();
  const format = useFormat();
  return (
    <Stack gap="xs">
      <Anchor component={Link} to="/accounts" size="sm">
        ← {text.toAccounts}
      </Anchor>
      <Group gap="sm">
        <Title order={2}>{account.name}</Title>
        {batch.status === "draft" && <Badge miw="max-content">{labels.draft}</Badge>}
      </Group>
      <Text c="dimmed">
        {account.product} · {account.currency}
      </Text>
      <Title order={3} fw={500}>
        {batch.period
          ? format.period(batch.period.first_day, batch.period.last_day)
          : text.noNewRows}
      </Title>
      <Text size="lg">{batch.filename ?? text.noFileName}</Text>
    </Stack>
  );
}

/** Where the User decides about a Draft, with what they must not overlook. */
function DraftDecision({
  batch,
  account,
  onConfirmed,
}: BatchProps & { onConfirmed: (record: Reconciliation) => void }) {
  const { draft: text } = useMessages();
  const format = useFormat();
  const [discarding, discard] = useDisclosure();
  const failed = batch.report?.counters.failed ?? 0;
  return (
    <Stack>
      {failed > 0 && (
        <Alert color="red" title={text.failedRows(format.count(failed))}>
          {text.failedRowsWhy}
          {batch.report?.has_internal_errors && ` ${text.failedByUs}`}
        </Alert>
      )}
      <ConfirmDraft batch={batch} account={account} onConfirmed={onConfirmed} />
      <Group>
        <Button color="red" variant="light" onClick={discard.open}>
          {text.discard}
        </Button>
      </Group>
      <Modal opened={discarding} onClose={discard.close} title={text.discardTitle} centered>
        <DiscardDraft
          batchId={batch.batch_id}
          accountName={account.name}
          onCancel={discard.close}
        />
      </Modal>
    </Stack>
  );
}
