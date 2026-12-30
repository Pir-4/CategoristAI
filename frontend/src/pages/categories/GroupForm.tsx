import { Alert, Button, Group, Stack, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { useState } from "react";
import { ErrorText, Message, useMessages } from "../../i18n";
import { placeError } from "../formErrors";
import { type CategoryGroup, useCreateGroup, useRenameGroup } from "./queries";

interface GroupFormProps {
  /** The group being renamed, or null to add one. */
  group: CategoryGroup | null;
  onSaved: () => void;
  onCancel: () => void;
}

/** Adds a Category Group, or renames one. */
export function GroupForm({ group, onSaved, onCancel }: GroupFormProps) {
  const { cancel, categories: labels, groupForm: text } = useMessages();
  const form = useForm({
    initialValues: { name: group?.name ?? "" },
    validate: {
      name: (value) =>
        value.trim() === "" ? <Message of={(m) => m.categoryForm.nameMissing} /> : null,
    },
  });
  const [formError, setFormError] = useState<Error | null>(null);
  const create = useCreateGroup();
  const rename = useRenameGroup();

  function submit({ name }: typeof form.values) {
    setFormError(null);
    // Per call, not on the hook: a panel already closed must not close the
    // next one when its answer arrives.
    const callbacks = {
      onSuccess: onSaved,
      onError: (error: Error) => {
        const { byField, alert } = placeError(error, ["name"], {
          category_group_name_already_taken: "name",
        });
        form.setErrors(byField);
        setFormError(alert);
      },
    };
    if (group) {
      rename.mutate({ id: group.id, name }, callbacks);
    } else {
      create.mutate({ name }, callbacks);
    }
  }

  return (
    <form noValidate onSubmit={form.onSubmit(submit, () => setFormError(null))}>
      <Stack>
        {formError && (
          <Alert color="red" title={text.saveFailed}>
            <ErrorText of={formError} />
          </Alert>
        )}
        <TextInput
          label={labels.name}
          description={text.nameHint}
          withAsterisk
          data-autofocus
          {...form.getInputProps("name")}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            {cancel}
          </Button>
          <Button type="submit" loading={create.isPending || rename.isPending}>
            {group ? text.save : labels.addGroup}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
