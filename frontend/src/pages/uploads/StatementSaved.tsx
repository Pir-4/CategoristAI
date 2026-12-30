import { Alert, Button, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { Message, useFormat, useMessages } from "../../i18n";
import { leftToFilePath } from "../accounts/leftToFileView";
import { type Account, useLeftToFileCounts } from "../accounts/queries";
import type { Reconciliation } from "./queries";

interface StatementSavedProps {
  record: Reconciliation;
  account: Account;
}

/**
 * What follows a confirmation: the statement is saved, said at once, and the
 * User is asked whether to file what the Account has left. With nothing to ask,
 * or no way to know, it goes on to the Accounts, and a notice tells the same.
 */
export function StatementSaved({ record, account }: StatementSavedProps) {
  const { draft: text } = useMessages();
  const format = useFormat();
  const navigate = useNavigate();
  const counts = useLeftToFileCounts();
  const [openedAt] = useState(Date.now);

  // Only a number read since: one from before the confirmation is in hand until then.
  const counted = counts.dataUpdatedAt >= openedAt;
  const left = counted ? (counts.data?.get(account.id) ?? 0) : undefined;
  // Once asked, the question outlives a later reading that fails.
  const failed = counts.isFetchedAfterMount && !counted;
  const nothingToAsk = failed || left === 0;

  useEffect(() => {
    if (nothingToAsk) {
      notifications.show({
        // One notice, however often this runs before the page is left.
        id: record.id,
        color: "green",
        title: <Message of={(m) => m.draft.confirmedNotice} />,
        message: <Outcome record={record} account={account} />,
      });
      navigate("/accounts");
    }
  }, [nothingToAsk, record, account, navigate]);

  return (
    // An Account's name can be one long word: it breaks rather than widen the page.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Alert color="green" title={text.confirmedNotice}>
        <Outcome record={record} account={account} />
      </Alert>
      {left === undefined ? (
        <Group gap="sm" wrap="nowrap">
          <Loader size="sm" />
          <Text>{text.countingLeft}</Text>
        </Group>
      ) : (
        <Title order={3}>{text.leftToFile(account.name, format.count(left))}</Title>
      )}
      <Text size="sm" c="dimmed">
        {text.leftToFileWhy}
      </Text>
      {/* Both from the start: a button that appeared late would move the other one. */}
      <Group>
        <Button disabled={!left} onClick={() => navigate(leftToFilePath(account.id))}>
          {text.fileNow}
        </Button>
        <Button variant="default" onClick={() => navigate("/accounts")}>
          {text.fileLater}
        </Button>
      </Group>
    </Stack>
  );
}

/** What the Reconciliation recorded. */
function Outcome({ record, account }: StatementSavedProps) {
  const { draft: text } = useMessages();
  const format = useFormat();
  const difference = record.available_difference;
  return (
    <Text span inherit style={{ overflowWrap: "anywhere" }}>
      {text.confirmedBalance(
        account.name,
        format.money(record.computed_available, account.currency),
      )}
      {Number(difference) !== 0 &&
        ` ${text.differenceRecorded(format.difference(difference, account.currency))}`}
    </Text>
  );
}
