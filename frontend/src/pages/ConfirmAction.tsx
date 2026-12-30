import { Alert, Button, Group, Stack, Text } from "@mantine/core";
import type { ReactNode } from "react";
import { ErrorText, useMessages } from "../i18n";

interface ConfirmActionProps {
  /** What it does, and what it leaves alone. */
  children: ReactNode;
  confirm: string;
  /** Red, for what cannot be taken back. */
  destructive?: boolean;
  /** The write that does it. */
  write: { error: Error | null; isPending: boolean };
  /** The heading of a failure. */
  failed: string;
  onConfirm: () => void;
  onCancel: () => void;
}

/** The body of a dialog that asks before something is done, and stays open when it fails. */
export function ConfirmAction({
  children,
  confirm,
  destructive = false,
  write,
  failed,
  onConfirm,
  onCancel,
}: ConfirmActionProps) {
  const { cancel } = useMessages();
  return (
    // A name can be one long word: it breaks rather than widen the dialog.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Text>{children}</Text>
      {write.error && (
        <Alert color="red" title={failed}>
          <ErrorText of={write.error} />
        </Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {cancel}
        </Button>
        <Button
          {...(destructive && { color: "red" })}
          loading={write.isPending}
          onClick={onConfirm}
        >
          {confirm}
        </Button>
      </Group>
    </Stack>
  );
}
