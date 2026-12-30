import { Alert, Button, Group, Stack, Text, Textarea, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { useState } from "react";
import { ApiError } from "../../api";
import { ErrorText, Message, useMessages } from "../../i18n";
import { placeError } from "../formErrors";
import { type Category, useCreateCategory, useUpdateCategory } from "./queries";

interface CategoryFormProps {
  /** The Category being edited, or null to add one. */
  category: Category | null;
  categories: Category[];
  onSaved: () => void;
  onCancel: () => void;
}

/** The archived Category a refused name belongs to, by its id. */
function archivedHolder(error: Error): string | null {
  if (!(error instanceof ApiError) || error.envelope?.code !== "category_name_taken_by_archived") {
    return null;
  }
  const id = error.envelope.details?.archived_category_id;
  return typeof id === "string" ? id : null;
}

/** Adds a Category, or renames and describes one. */
export function CategoryForm({ category, categories, onSaved, onCancel }: CategoryFormProps) {
  const { cancel, categories: labels, categoryForm: text } = useMessages();
  const form = useForm({
    initialValues: { name: category?.name ?? "", description: category?.description ?? "" },
    // Only what is missing. Lengths are the backend's rules, and its messages
    // come back beside the fields.
    validate: {
      name: (value) =>
        value.trim() === "" ? <Message of={(m) => m.categoryForm.nameMissing} /> : null,
    },
  });
  const [formError, setFormError] = useState<Error | null>(null);
  const [holderId, setHolderId] = useState<string | null>(null);
  const create = useCreateCategory();
  const update = useUpdateCategory();
  const bringBack = useUpdateCategory();

  // The offer stands beside the refusal, which goes when the name is changed.
  const holder =
    form.errors.name === undefined ? undefined : categories.find((each) => each.id === holderId);

  function forgetRefusal() {
    setFormError(null);
    setHolderId(null);
    bringBack.reset();
  }

  function submit(values: typeof form.values) {
    forgetRefusal();
    const body = {
      name: values.name,
      // Emptied, it is cleared: the backend takes no empty text.
      description: values.description.trim() || null,
    };
    // Per call, not on the hook: a panel already closed must not close the
    // next one when its answer arrives.
    const callbacks = {
      onSuccess: onSaved,
      onError: (error: Error) => {
        const { byField, alert } = placeError(error, ["name", "description"], {
          category_name_already_taken: "name",
          category_name_taken_by_archived: "name",
        });
        form.setErrors(byField);
        setFormError(alert);
        setHolderId(archivedHolder(error));
      },
    };
    if (category) {
      update.mutate({ id: category.id, ...body }, callbacks);
    } else {
      create.mutate(body, callbacks);
    }
  }

  return (
    <form noValidate onSubmit={form.onSubmit(submit, forgetRefusal)}>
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
        {holder && (
          <Alert color="yellow">
            <Stack align="flex-start" gap="xs">
              <Text size="sm">{text.bringBackWhy}</Text>
              {bringBack.error && (
                <Text size="sm" c="red" role="alert">
                  <ErrorText of={bringBack.error} />
                </Text>
              )}
              <Button
                size="xs"
                loading={bringBack.isPending}
                onClick={() =>
                  bringBack.mutate({ id: holder.id, is_active: true }, { onSuccess: onSaved })
                }
              >
                {text.bringBack(holder.name)}
              </Button>
            </Stack>
          </Alert>
        )}
        <Textarea
          label={labels.description}
          description={text.descriptionHint}
          autosize
          minRows={2}
          {...form.getInputProps("description")}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            {cancel}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {category ? text.save : labels.add}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
