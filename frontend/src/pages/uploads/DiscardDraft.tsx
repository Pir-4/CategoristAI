import { Alert, Button, Group, Stack, Text } from "@mantine/core";
import { useNavigate } from "react-router";
import { ErrorText, useMessages } from "../../i18n";
import { useDiscardDraft } from "./queries";

interface DiscardDraftProps {
  batchId: string;
  accountName: string;
  onCancel: () => void;
}

/** Asks before throwing a Draft away, then returns to the Accounts. */
export function DiscardDraft({ batchId, accountName, onCancel }: DiscardDraftProps) {
  const { cancel, draft: text } = useMessages();
  const navigate = useNavigate();
  const discard = useDiscardDraft();

  return (
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Text>{text.discardWarning(accountName)}</Text>
      {discard.error && (
        <Alert color="red" title={text.discardFailed}>
          <ErrorText of={discard.error} />
        </Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {cancel}
        </Button>
        <Button
          color="red"
          loading={discard.isPending}
          onClick={() =>
            discard.mutate({ id: batchId }, { onSuccess: () => navigate("/accounts") })
          }
        >
          {text.discard}
        </Button>
      </Group>
    </Stack>
  );
}
