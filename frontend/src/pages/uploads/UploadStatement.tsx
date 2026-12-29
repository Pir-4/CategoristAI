import { Alert, Button, FileButton, Group, Modal, Stack, Text } from "@mantine/core";
import { Link, useNavigate } from "react-router";
import { ApiError } from "../../api";
import { ErrorText, useMessages } from "../../i18n";
import type { Account } from "../accounts/queries";
import { useUploadStatement } from "./queries";

/** The Draft a refused upload found in its way, when the refusal names it. */
function draftInTheWay(error: Error | null): string | null {
  if (!(error instanceof ApiError) || error.envelope?.code !== "draft_already_open") {
    return null;
  }
  const id = error.envelope.details?.batch_id;
  return typeof id === "string" ? id : null;
}

interface UploadStatementProps {
  opened: boolean;
  account: Account;
  onClose: () => void;
}

/**
 * Takes a statement for one Account and leads to the Draft it became. The
 * file is sent as soon as it is chosen; a refused one is explained here, with
 * the button to choose another still in place.
 */
export function UploadStatement({ opened, account, onClose }: UploadStatementProps) {
  const { cancel, accounts: labels, upload: text } = useMessages();
  const navigate = useNavigate();
  const upload = useUploadStatement();
  const fileName = upload.variables?.file.name;
  const draftId = draftInTheWay(upload.error);

  function close() {
    // Forgets the upload, so that one still under way when the User left
    // does not take them to its Draft: the list will show it.
    upload.reset();
    onClose();
  }

  function send(file: File | null) {
    if (file === null) {
      return;
    }
    upload.mutate(
      { accountId: account.id, file },
      { onSuccess: ({ batch_id }) => navigate(`/uploads/${batch_id}`) },
    );
  }

  return (
    <Modal
      opened={opened}
      onClose={close}
      title={text.title}
      centered
      // A stray click must not lose the answer; the close button still works.
      closeOnClickOutside={!upload.isPending}
      closeOnEscape={!upload.isPending}
    >
      <Stack style={{ overflowWrap: "anywhere" }}>
        <Text fw={600} size="lg">
          {account.name}
        </Text>
        <Text size="sm">{text.hint}</Text>
        {upload.error && (
          <Alert color="red" title={text.refused(fileName ?? "")}>
            <Stack align="flex-start">
              <ErrorText of={upload.error} />
              {draftId && (
                <Button size="xs" component={Link} to={`/uploads/${draftId}`}>
                  {labels.openDraft}
                </Button>
              )}
            </Stack>
          </Alert>
        )}
        {upload.isPending && (
          <Text size="sm" c="dimmed" role="status">
            {text.working(fileName ?? "")}
          </Text>
        )}
        <Group justify="flex-end">
          {/* An upload under way cannot be called back: no Cancel for it. */}
          <Button variant="default" onClick={close} disabled={upload.isPending}>
            {cancel}
          </Button>
          <FileButton
            accept=".csv,text/csv"
            onChange={send}
            // Emptied as the picker opens, or choosing the same file again,
            // corrected and saved, would count as no change.
            inputProps={{
              onClick: (event) => {
                event.currentTarget.value = "";
              },
            }}
          >
            {(props) => (
              <Button {...props} loading={upload.isPending} data-autofocus>
                {upload.error ? text.chooseAnother : text.choose}
              </Button>
            )}
          </FileButton>
        </Group>
      </Stack>
    </Modal>
  );
}
