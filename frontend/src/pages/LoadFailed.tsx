import { Alert, Button, Stack } from "@mantine/core";
import type { UseQueryResult } from "@tanstack/react-query";
import { ErrorText, useMessages } from "../i18n";

interface ListsFailedProps {
  title: string;
  /** Those the page needs together. */
  queries: Pick<UseQueryResult, "error" | "isFetching" | "refetch">[];
}

/** `LoadFailed` for several queries, none of use without the others: asks again for those that failed. */
export function ListsFailed({ title, queries }: ListsFailedProps) {
  const failed = queries.filter((query) => query.error);
  const [first] = failed;
  return first?.error ? (
    <LoadFailed
      title={title}
      error={first.error}
      retrying={failed.some((query) => query.isFetching)}
      onRetry={() => {
        for (const query of failed) {
          query.refetch();
        }
      }}
    />
  ) : null;
}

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
