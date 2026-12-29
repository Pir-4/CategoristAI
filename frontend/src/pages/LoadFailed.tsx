import { Alert, Button, Stack } from "@mantine/core";
import { ErrorText, useMessages } from "../i18n";

interface LoadFailedProps {
  title: string;
  error: Error;
  retrying: boolean;
  onRetry: () => void;
}

/** What a page shows in place of data it could not load, with a way to try again. */
export function LoadFailed({ title, error, retrying, onRetry }: LoadFailedProps) {
  const { tryAgain } = useMessages();
  return (
    <Alert color="red" title={title}>
      <Stack align="flex-start">
        <ErrorText of={error} />
        <Button size="xs" variant="default" loading={retrying} onClick={onRetry}>
          {tryAgain}
        </Button>
      </Stack>
    </Alert>
  );
}
