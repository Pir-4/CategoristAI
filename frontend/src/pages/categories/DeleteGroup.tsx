import { Alert, Button, Group, Stack, Text } from "@mantine/core";
import { ErrorText, useMessages } from "../../i18n";
import { type CategoryGroup, useDeleteGroup } from "./queries";

/** Says what deleting a group keeps before it is done. */
export function DeleteGroup({ group, onDone }: { group: CategoryGroup; onDone: () => void }) {
  const { cancel, deleteGroup: text } = useMessages();
  const remove = useDeleteGroup();
  return (
    <Stack>
      <Text>{text.what(group.name)}</Text>
      {remove.error && (
        <Alert color="red" title={text.failed}>
          <ErrorText of={remove.error} />
        </Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          {cancel}
        </Button>
        <Button
          color="red"
          loading={remove.isPending}
          onClick={() => remove.mutate(group.id, { onSuccess: onDone })}
        >
          {text.confirm}
        </Button>
      </Group>
    </Stack>
  );
}
