import { ActionIcon, Badge, Group, Menu, Table, Text } from "@mantine/core";
import type { ReactNode } from "react";
import { useMessages } from "../../i18n";
import { WIDE, whole } from "../tables";
import { type Category, type CategoryGroup, underGroups } from "./queries";

interface CategoryTableProps {
  /** All of them: a group whose Categories are all archived says so. */
  categories: Category[];
  groups: CategoryGroup[];
  showArchived: boolean;
  /** The id of the Category being brought back, or null. */
  bringingBack: string | null;
  onEdit: (category: Category) => void;
  onArchive: (category: Category) => void;
  onBringBack: (category: Category) => void;
  onRenameGroup: (group: CategoryGroup) => void;
  onDeleteGroup: (group: CategoryGroup) => void;
}

/**
 * The Categories under the headings of their groups, those in none last. A
 * User without groups sees a plain list.
 */
export function CategoryTable({
  categories,
  groups,
  showArchived,
  bringingBack,
  onEdit,
  onArchive,
  onBringBack,
  onRenameGroup,
  onDeleteGroup,
}: CategoryTableProps) {
  const { categories: text } = useMessages();
  return (
    <Table verticalSpacing="sm">
      <Table.Thead style={whole}>
        <Table.Tr>
          <Table.Th>{text.name}</Table.Th>
          <Table.Th visibleFrom={WIDE}>{text.description}</Table.Th>
          <Table.Th aria-label={text.actions} />
        </Table.Tr>
      </Table.Thead>
      {underGroups(categories, groups).map(({ group, categories: inside }) => {
        const shown = showArchived ? inside : inside.filter((category) => category.is_active);
        // An empty group is there to be filled; there is no such thing as an
        // empty "Without a group".
        if (group === null && shown.length === 0) {
          return null;
        }
        return (
          <Table.Tbody key={group?.id ?? null}>
            {groups.length > 0 && (
              <GroupRow
                group={group}
                onRename={() => group && onRenameGroup(group)}
                onDelete={() => group && onDeleteGroup(group)}
              />
            )}
            {shown.map((category) => (
              <CategoryRow
                key={category.id}
                category={category}
                switching={bringingBack === category.id}
                onEdit={() => onEdit(category)}
                onArchive={() => onArchive(category)}
                onBringBack={() => onBringBack(category)}
              />
            ))}
            {shown.length === 0 && (
              <Table.Tr>
                <Table.Td colSpan={3}>
                  <Text size="sm" c="dimmed">
                    {inside.length === 0 ? text.emptyGroup : text.archivedGroup}
                  </Text>
                </Table.Td>
              </Table.Tr>
            )}
          </Table.Tbody>
        );
      })}
    </Table>
  );
}

interface GroupRowProps {
  /** Null for the Categories in no group: a heading with nothing to change. */
  group: CategoryGroup | null;
  onRename: () => void;
  onDelete: () => void;
}

/** The heading of one group, and what can be done with it. */
function GroupRow({ group, onRename, onDelete }: GroupRowProps) {
  const { categories: text } = useMessages();
  return (
    <Table.Tr bg="var(--mantine-color-default-hover)">
      <Table.Th scope="rowgroup" {...(!group && { c: "dimmed" })}>
        {group?.name ?? text.noGroup}
      </Table.Th>
      <Table.Td visibleFrom={WIDE} />
      <Table.Td ta="right">
        {group && (
          <RowMenu label={text.actionsForGroup(group.name)}>
            <Menu.Item onClick={onRename}>{text.renameGroupAction}</Menu.Item>
            <Menu.Item onClick={onDelete}>{text.deleteGroupAction}</Menu.Item>
          </RowMenu>
        )}
      </Table.Td>
    </Table.Tr>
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
        <RowMenu label={text.actionsFor(category.name)} loading={switching}>
          <Menu.Item onClick={onEdit}>{text.editAction}</Menu.Item>
          {category.is_active ? (
            <Menu.Item onClick={onArchive}>{text.archiveAction}</Menu.Item>
          ) : (
            <Menu.Item onClick={onBringBack}>{text.bringBackAction}</Menu.Item>
          )}
        </RowMenu>
      </Table.Td>
    </Table.Tr>
  );
}

/** The menu at the end of a row. */
function RowMenu(props: { label: string; loading?: boolean | undefined; children: ReactNode }) {
  return (
    <Menu position="bottom-end">
      <Menu.Target>
        <ActionIcon
          variant="subtle"
          color="gray"
          aria-label={props.label}
          loading={props.loading ?? false}
        >
          ⋯
        </ActionIcon>
      </Menu.Target>
      <Menu.Dropdown>{props.children}</Menu.Dropdown>
    </Menu>
  );
}
