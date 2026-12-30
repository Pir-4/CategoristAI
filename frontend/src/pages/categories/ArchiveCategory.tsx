import { Alert, Button, Group, Stack, Text } from "@mantine/core";
import { ErrorText, useMessages } from "../../i18n";
import { type Category, useUpdateCategory } from "./queries";

/** Says what archiving keeps before it is done. */
export function ArchiveCategory({ category, onDone }: { category: Category; onDone: () => void }) {
  const { cancel, archiveCategory: text } = useMessages();
  const archive = useUpdateCategory();
  return (
    <Stack>
      <Text>{text.what(category.name)}</Text>
      {archive.error && (
        <Alert color="red" title={text.failed}>
          <ErrorText of={archive.error} />
        </Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          {cancel}
        </Button>
        <Button
          loading={archive.isPending}
          onClick={() =>
            archive.mutate({ id: category.id, is_active: false }, { onSuccess: onDone })
          }
        >
          {text.confirm}
        </Button>
      </Group>
    </Stack>
  );
}
