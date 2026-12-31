import {
  Alert,
  Button,
  Group,
  Radio,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { useState } from "react";
import { ApiError } from "../../api";
import { ErrorText, Message, useMessages } from "../../i18n";
import { placeError } from "../formErrors";
import {
  type Category,
  type CategoryGroup,
  KINDS,
  useCreateCategory,
  useUpdateCategory,
} from "./queries";

// An option of its own: a cross that empties the field is out of a keyboard's reach.
const NO_GROUP = "";

interface CategoryFormProps {
  /** The Category being edited, or null to add one. */
  category: Category | null;
  categories: Category[];
  groups: CategoryGroup[];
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

/** Adds a Category, or renames and describes one, says its Kind and puts it into a group. */
export function CategoryForm({
  category,
  categories,
  groups,
  onSaved,
  onCancel,
}: CategoryFormProps) {
  const { cancel, categories: labels, categoryForm: text } = useMessages();
  const form = useForm({
    initialValues: {
      name: category?.name ?? "",
      kind: category?.kind ?? KINDS[0],
      description: category?.description ?? "",
      group_id: category?.group_id ?? NO_GROUP,
    },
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

  // One deleted elsewhere meanwhile is none: in the field and in what is sent.
  const chosen = form.values.group_id;
  const groupId = groups.some((group) => group.id === chosen) ? chosen : NO_GROUP;

  function forgetRefusal() {
    setFormError(null);
    setHolderId(null);
    bringBack.reset();
  }

  function submit(values: typeof form.values) {
    forgetRefusal();
    const body = {
      name: values.name,
      kind: values.kind,
      // Emptied, it is cleared: the backend takes no empty text.
      description: values.description.trim() || null,
      group_id: groupId === NO_GROUP ? null : groupId,
    };
    // Per call, not on the hook: a panel already closed must not close the
    // next one when its answer arrives.
    const callbacks = {
      onSuccess: onSaved,
      onError: (error: Error) => {
        const { byField, alert } = placeError(error, ["name", "kind", "description", "group_id"], {
          category_name_already_taken: "name",
          category_name_taken_by_archived: "name",
          category_group_reference_not_found: "group_id",
        });
        form.setErrors(byField);
        setFormError(alert);
        setHolderId(archivedHolder(error));
      },
    };
    if (category) {
      // Only what was changed here. The Category this form was opened with may
      // be old by now: sent back, it would undo a change made in another tab.
      const changed = {
        ...(form.isDirty("name") && { name: body.name }),
        ...(form.isDirty("kind") && { kind: body.kind }),
        ...(form.isDirty("description") && { description: body.description }),
        ...(form.isDirty("group_id") && { group_id: body.group_id }),
      };
      update.mutate({ id: category.id, ...changed }, callbacks);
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
        <Radio.Group label={text.kind} description={text.kindHint} {...form.getInputProps("kind")}>
          <Stack gap="xs" mt="xs">
            {KINDS.map((kind) => (
              <Radio
                key={kind}
                value={kind}
                label={labels.kinds[kind]}
                description={kind === "savings" && text.savingsHint}
              />
            ))}
          </Stack>
        </Radio.Group>
        <Textarea
          label={labels.description}
          description={text.descriptionHint}
          autosize
          minRows={2}
          {...form.getInputProps("description")}
        />
        {(groups.length > 0 || form.errors.group_id) && (
          <Select
            label={text.group}
            description={text.groupHint}
            data={[
              { value: NO_GROUP, label: labels.noGroup },
              ...groups.map((group) => ({ value: group.id, label: group.name })),
            ]}
            allowDeselect={false}
            {...form.getInputProps("group_id")}
            value={groupId}
          />
        )}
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
