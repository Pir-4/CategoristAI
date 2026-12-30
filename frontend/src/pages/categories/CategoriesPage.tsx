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
import { placed } from "../arranging";
import { LoadFailed } from "../LoadFailed";
import { usePanel } from "../usePanel";
import { ArchiveCategory } from "./ArchiveCategory";
import { CategoryForm } from "./CategoryForm";
import { CategoryTable } from "./CategoryTable";
import { DeleteGroup } from "./DeleteGroup";
import { GroupForm } from "./GroupForm";
import { MoveCategory } from "./MoveCategory";
import {
  type Category,
  type CategoryGroup,
  useCategories,
  useCategoryGroups,
  usePlaceCategory,
  usePlaceGroup,
  useUpdateCategory,
} from "./queries";

/** The User's Categories under their groups, and the panels that change either. */
export function CategoriesPage() {
  const { arranging, categories: text, moveCategory, archiveCategory, deleteGroup } = useMessages();
  const categories = useCategories();
  const groups = useCategoryGroups();
  const bringBack = useUpdateCategory();
  const place = usePlaceCategory();
  const placeGroup = usePlaceGroup();
  const [showArchived, setShowArchived] = useState(false);
  const form = usePanel<Category | null>(null);
  const archiving = usePanel<Category | null>(null);
  const moving = usePanel<Category | null>(null);
  const groupForm = usePanel<CategoryGroup | null>(null);
  const deleting = usePanel<CategoryGroup | null>(null);

  // A refusal to bring one back or to move it is about that attempt: the next
  // action dismisses it.
  function forgetRefusals() {
    for (const write of [bringBack, place, placeGroup]) {
      if (write.isError) {
        write.reset();
      }
    }
  }

  function openPanel<T>(panel: { open: (about: T) => void }, about: T) {
    forgetRefusals();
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

  // What is moved is shown in its new place while that is being saved, and goes
  // back by itself if it is refused.
  const { data: read } = categories;
  const moved = place.isPending && read.find((each) => each.id === place.variables.id);
  const all = moved
    ? placed(read, { ...moved, group_id: place.variables.group_id }, place.variables.before_id)
    : read;
  const movedGroup =
    placeGroup.isPending && groups.data.find((each) => each.id === placeGroup.variables.id);
  const allGroups = movedGroup
    ? placed(groups.data, movedGroup, placeGroup.variables.before_id)
    : groups.data;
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

      {[place, placeGroup].map(
        (write, index) =>
          write.error && (
            <Alert
              key={index === 0 ? "category" : "group"}
              color="red"
              title={arranging.failed}
              withCloseButton
              onClose={() => write.reset()}
            >
              <ErrorText of={write.error} />
            </Alert>
          ),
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
          groups={allGroups}
          showArchived={showArchived}
          bringingBack={bringBack.isPending ? bringBack.variables.id : null}
          onEdit={(category) => openPanel(form, category)}
          onMove={(category) => openPanel(moving, category)}
          onPlace={(category, group_id, before_id) => {
            forgetRefusals();
            place.mutate({ id: category.id, group_id, before_id });
          }}
          onPlaceGroup={(group, before_id) => {
            forgetRefusals();
            placeGroup.mutate({ id: group.id, before_id });
          }}
          placing={place.isPending || placeGroup.isPending}
          onArchive={(category) => openPanel(archiving, category)}
          onBringBack={(category) => {
            forgetRefusals();
            bringBack.mutate({ id: category.id, is_active: true });
          }}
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

      <Modal opened={moving.opened} onClose={moving.close} title={moveCategory.title} centered>
        {moving.about && (
          <MoveCategory
            key={moving.key}
            category={moving.about}
            groups={groups.data}
            onAddGroup={() => {
              moving.close();
              groupForm.open(null);
            }}
            onDone={moving.close}
          />
        )}
      </Modal>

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
