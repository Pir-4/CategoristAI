import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Center,
  Drawer,
  EmptyState,
  Group,
  Loader,
  Menu,
  Modal,
  Stack,
  Switch,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { useState } from "react";
import { ErrorText, useMessages } from "../../i18n";
import { LoadFailed } from "../LoadFailed";
import { WIDE, whole } from "../tables";
import { usePanel } from "../usePanel";
import { ArchiveCategory } from "./ArchiveCategory";
import { CategoryForm } from "./CategoryForm";
import { type Category, useCategories, useUpdateCategory } from "./queries";

/** The User's Categories: the list, and the panels that add, edit and archive. */
export function CategoriesPage() {
  const { categories: text, archiveCategory } = useMessages();
  const categories = useCategories();
  const bringBack = useUpdateCategory();
  const [showArchived, setShowArchived] = useState(false);
  const form = usePanel<Category | null>(null);
  const archiving = usePanel<Category | null>(null);

  // A refusal to bring one back is about that attempt: the next action dismisses it.
  function openPanel(panel: typeof form, category: Category | null) {
    if (bringBack.isError) {
      bringBack.reset();
    }
    panel.open(category);
  }

  if (categories.data === undefined) {
    return categories.error ? (
      <LoadFailed
        title={text.loadFailed}
        error={categories.error}
        retrying={categories.isFetching}
        onRetry={() => categories.refetch()}
      />
    ) : (
      <Center py="xl">
        <Loader />
      </Center>
    );
  }

  const all = categories.data;
  const shown = showArchived ? all : all.filter((category) => category.is_active);
  const addButton = <Button onClick={() => openPanel(form, null)}>{text.add}</Button>;

  return (
    // A name can be one long word: it breaks rather than widen the page.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Group justify="space-between">
        <Title order={2}>{text.title}</Title>
        {all.length > 0 && (
          <Group>
            <Switch
              label={text.showArchived}
              checked={showArchived}
              onChange={(event) => setShowArchived(event.currentTarget.checked)}
            />
            {addButton}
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

      {all.length === 0 && (
        <EmptyState py="xl" title={text.none} description={text.noneHint}>
          <EmptyState.Actions>{addButton}</EmptyState.Actions>
        </EmptyState>
      )}
      {all.length > 0 && shown.length === 0 && (
        <EmptyState py="xl" title={text.allArchived} description={text.allArchivedHint} />
      )}
      {shown.length > 0 && (
        <Table verticalSpacing="sm">
          <Table.Thead style={whole}>
            <Table.Tr>
              <Table.Th>{text.name}</Table.Th>
              <Table.Th visibleFrom={WIDE}>{text.description}</Table.Th>
              <Table.Th aria-label={text.actions} />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.map((category) => (
              <CategoryRow
                key={category.id}
                category={category}
                switching={bringBack.isPending && bringBack.variables.id === category.id}
                onEdit={() => openPanel(form, category)}
                onArchive={() => openPanel(archiving, category)}
                onBringBack={() => bringBack.mutate({ id: category.id, is_active: true })}
              />
            ))}
          </Table.Tbody>
        </Table>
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
          onSaved={form.close}
          onCancel={form.close}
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
    </Stack>
  );
}

interface CategoryRowProps {
  category: Category;
  /** Being brought back. */
  switching: boolean;
  onEdit: () => void;
  onArchive: () => void;
  onBringBack: () => void;
}

/** One Category in the list: what it is for, and what can be done with it. */
function CategoryRow({ category, switching, onEdit, onArchive, onBringBack }: CategoryRowProps) {
  const { categories: text } = useMessages();
  return (
    <Table.Tr>
      <Table.Td>
        <Group gap="xs">
          <Text inherit fw={500}>
            {category.name}
          </Text>
          {!category.is_active && (
            <Badge color="gray" variant="light" size="sm" miw="max-content">
              {text.archived}
            </Badge>
          )}
        </Group>
        <Text size="sm" c="dimmed" hiddenFrom={WIDE}>
          {category.description}
        </Text>
      </Table.Td>
      <Table.Td visibleFrom={WIDE}>{category.description}</Table.Td>
      <Table.Td ta="right">
        <Menu position="bottom-end">
          <Menu.Target>
            <ActionIcon
              variant="subtle"
              color="gray"
              aria-label={text.actionsFor(category.name)}
              loading={switching}
            >
              ⋯
            </ActionIcon>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item onClick={onEdit}>{text.editAction}</Menu.Item>
            {category.is_active ? (
              <Menu.Item onClick={onArchive}>{text.archiveAction}</Menu.Item>
            ) : (
              <Menu.Item onClick={onBringBack}>{text.bringBackAction}</Menu.Item>
            )}
          </Menu.Dropdown>
        </Menu>
      </Table.Td>
    </Table.Tr>
  );
}
