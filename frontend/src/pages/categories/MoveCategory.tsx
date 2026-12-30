import { Alert, Button, Group, Radio, Stack, Text } from "@mantine/core";
import { type FormEvent, useState } from "react";
import { ErrorText, useMessages } from "../../i18n";
import { type Category, type CategoryGroup, useUpdateCategory } from "./queries";

const NO_GROUP = "";

interface MoveCategoryProps {
  category: Category;
  groups: CategoryGroup[];
  onAddGroup: () => void;
  onDone: () => void;
}

/**
 * Puts a Category into a group, moves it to another or takes it out. The way
 * to do it by keyboard and on a phone, where there is no dragging.
 */
export function MoveCategory({ category, groups, onAddGroup, onDone }: MoveCategoryProps) {
  const { cancel, categories: labels, moveCategory: text } = useMessages();
  const move = useUpdateCategory();
  // One deleted elsewhere meanwhile is none.
  const known = (id: string | null) => groups.find((group) => group.id === id)?.id ?? NO_GROUP;
  const current = known(category.group_id);
  const [picked, setPicked] = useState(current);
  const chosen = known(picked);

  if (groups.length === 0) {
    return (
      <Stack>
        <Text>{text.noGroups}</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {cancel}
          </Button>
          <Button onClick={onAddGroup}>{labels.addGroup}</Button>
        </Group>
      </Stack>
    );
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (chosen === current) {
      onDone();
      return;
    }
    move.mutate({ id: category.id, group_id: chosen || null }, { onSuccess: onDone });
  }

  return (
    <form onSubmit={submit}>
      <Stack style={{ overflowWrap: "anywhere" }}>
        <Radio.Group label={text.which(category.name)} value={chosen} onChange={setPicked}>
          <Stack gap="sm" mt="sm">
            {[...groups, { id: NO_GROUP, name: labels.noGroup }].map(({ id, name }) => (
              <Radio
                key={id}
                value={id}
                label={name}
                {...(id === current && { "data-autofocus": true })}
              />
            ))}
          </Stack>
        </Radio.Group>
        {move.error && (
          <Alert color="red" title={labels.moveFailed}>
            <ErrorText of={move.error} />
          </Alert>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {cancel}
          </Button>
          <Button type="submit" loading={move.isPending}>
            {text.confirm}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
