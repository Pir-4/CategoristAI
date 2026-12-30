import {
  Alert,
  Button,
  Center,
  Drawer,
  EmptyState,
  Group,
  Loader,
  Modal,
  Stack,
  Switch,
  Title,
} from "@mantine/core";
import { useState } from "react";
import { ErrorText, useMessages } from "../../i18n";
import { LoadFailed } from "../LoadFailed";
import { usePanel } from "../usePanel";
import { ArchiveCategory } from "./ArchiveCategory";
import { CategoryForm } from "./CategoryForm";
import { CategoryTable } from "./CategoryTable";
import { DeleteGroup } from "./DeleteGroup";
import { GroupForm } from "./GroupForm";
import {
  type Category,
  type CategoryGroup,
  useCategories,
  useCategoryGroups,
  useUpdateCategory,
} from "./queries";

/** The User's Categories under their groups, and the panels that change either. */
export function CategoriesPage() {
  const { categories: text, archiveCategory, deleteGroup } = useMessages();
  const categories = useCategories();
  const groups = useCategoryGroups();
  const bringBack = useUpdateCategory();
  const [showArchived, setShowArchived] = useState(false);
  const form = usePanel<Category | null>(null);
  const archiving = usePanel<Category | null>(null);
  const groupForm = usePanel<CategoryGroup | null>(null);
  const deleting = usePanel<CategoryGroup | null>(null);

  // A refusal to bring one back is about that attempt: the next action dismisses it.
  function openPanel<T>(panel: { open: (about: T) => void }, about: T) {
    if (bringBack.isError) {
      bringBack.reset();
    }
    panel.open(about);
  }

  if (categories.data === undefined || groups.data === undefined) {
    // One is no use without the other, so whichever failed is asked for again.
    const failed = [categories, groups].filter((query) => query.isError);
    const [first] = failed;
    return first?.error ? (
      <LoadFailed
        title={text.loadFailed}
        error={first.error}
        retrying={failed.some((query) => query.isFetching)}
        onRetry={() => {
          for (const query of failed) {
            query.refetch();
          }
        }}
      />
    ) : (
      <Center py="xl">
        <Loader />
      </Center>
    );
  }

  const all = categories.data;
  const shown = showArchived ? all : all.filter((category) => category.is_active);
  const isEmpty = all.length === 0 && groups.data.length === 0;
  const addButtons = (
    <>
      <Button variant="default" onClick={() => openPanel(groupForm, null)}>
        {text.addGroup}
      </Button>
      <Button onClick={() => openPanel(form, null)}>{text.add}</Button>
    </>
  );

  return (
    // A name can be one long word: it breaks rather than widen the page.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Group justify="space-between">
        <Title order={2}>{text.title}</Title>
        {!isEmpty && (
          <Group>
            <Switch
              label={text.showArchived}
              checked={showArchived}
              onChange={(event) => setShowArchived(event.currentTarget.checked)}
            />
            {addButtons}
          </Group>
        )}
      </Group>

      {bringBack.error && (
        <Alert
          color="red"
          title={text.bringBackFailed}
          withCloseButton
          onClose={() => bringBack.reset()}
        >
          <ErrorText of={bringBack.error} />
        </Alert>
      )}

      {isEmpty && (
        <EmptyState py="xl" title={text.none} description={text.noneHint}>
          <EmptyState.Actions>{addButtons}</EmptyState.Actions>
        </EmptyState>
      )}
      {all.length > 0 && shown.length === 0 && groups.data.length === 0 && (
        <EmptyState py="xl" title={text.allArchived} description={text.allArchivedHint} />
      )}
      {(shown.length > 0 || groups.data.length > 0) && (
        <CategoryTable
          categories={all}
          groups={groups.data}
          showArchived={showArchived}
          bringingBack={bringBack.isPending ? bringBack.variables.id : null}
          onEdit={(category) => openPanel(form, category)}
          onArchive={(category) => openPanel(archiving, category)}
          onBringBack={(category) => bringBack.mutate({ id: category.id, is_active: true })}
          onRenameGroup={(group) => openPanel(groupForm, group)}
          onDeleteGroup={(group) => openPanel(deleting, group)}
        />
      )}

      <Drawer
        opened={form.opened}
        onClose={form.close}
        position="right"
        title={form.about ? text.edit : text.add}
        // Light enough to keep reading the list beside the panel.
        overlayProps={{ backgroundOpacity: 0.15 }}
      >
        <CategoryForm
          key={form.key}
          category={form.about}
          categories={all}
          groups={groups.data}
          onSaved={form.close}
          onCancel={form.close}
        />
      </Drawer>

      <Drawer
        opened={groupForm.opened}
        onClose={groupForm.close}
        position="right"
        title={groupForm.about ? text.renameGroup : text.addGroup}
        overlayProps={{ backgroundOpacity: 0.15 }}
      >
        <GroupForm
          key={groupForm.key}
          group={groupForm.about}
          onSaved={groupForm.close}
          onCancel={groupForm.close}
        />
      </Drawer>

      <Modal
        opened={archiving.opened}
        onClose={archiving.close}
        title={archiveCategory.title}
        centered
      >
        {archiving.about && (
          <ArchiveCategory
            key={archiving.key}
            category={archiving.about}
            onDone={archiving.close}
          />
        )}
      </Modal>

      <Modal opened={deleting.opened} onClose={deleting.close} title={deleteGroup.title} centered>
        {deleting.about && (
          <DeleteGroup key={deleting.key} group={deleting.about} onDone={deleting.close} />
        )}
      </Modal>
    </Stack>
  );
}
