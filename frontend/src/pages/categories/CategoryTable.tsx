import { ActionIcon, Badge, Group, Menu, Table, Text } from "@mantine/core";
import type { ReactNode } from "react";
import { useMessages } from "../../i18n";
import { after, Grip, MoveItems, staysAt, useDragging } from "../arranging";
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
  onMove: (category: Category) => void;
  /** Puts a Category into a group, null for none, before another there, null for last. */
  onPlace: (category: Category, groupId: string | null, beforeId: string | null) => void;
  onPlaceGroup: (group: CategoryGroup, beforeId: string | null) => void;
  /** Whether such a change is being saved. The next one waits for it. */
  placing: boolean;
  onArchive: (category: Category) => void;
  onBringBack: (category: Category) => void;
  onRenameGroup: (group: CategoryGroup) => void;
  onDeleteGroup: (group: CategoryGroup) => void;
}

type Dragged = { category: Category } | { group: CategoryGroup };

/**
 * The Categories under the headings of their groups, those in none last. A
 * User without groups sees a plain list. Groups are dragged by their headings,
 * and Categories within a group and between them; the menus do the same without
 * a mouse.
 */
export function CategoryTable({
  categories,
  groups,
  showArchived,
  bringingBack,
  onEdit,
  onMove,
  onPlace,
  onPlaceGroup,
  placing,
  onArchive,
  onBringBack,
  onRenameGroup,
  onDeleteGroup,
}: CategoryTableProps) {
  const { categories: text } = useMessages();
  const { dragged, source, target } = useDragging<Dragged>(!placing);
  const draggedId = dragged && ("group" in dragged ? dragged.group.id : dragged.category.id);

  /** Where a group's own rows, or its heading, put what is dropped on them. */
  function onSection(group: CategoryGroup | null, inside: Category[]) {
    return target(group?.id ?? "none", (what, half) => {
      if ("category" in what) {
        const { category } = what;
        // In its own group it is put between the rows.
        return inside.some((each) => each.id === category.id)
          ? null
          : { at: "inside", drop: () => onPlace(category, group?.id ?? null, null) };
      }
      // Those in no group are always last, so there is only a place before them.
      const at = group === null ? "top" : half;
      const beforeId = group && (at === "top" ? group.id : after(groups, group.id));
      return staysAt(groups, what.group.id, beforeId)
        ? null
        : { at, drop: () => onPlaceGroup(what.group, beforeId) };
    });
  }

  /** Where a Category's row puts another one: before it or after it. */
  function onRow(row: Category, group: CategoryGroup | null, inside: Category[]) {
    return target(row.id, (what, half) => {
      if ("group" in what) {
        return null;
      }
      const beforeId = half === "top" ? row.id : after(inside, row.id);
      return staysAt(inside, what.category.id, beforeId)
        ? null
        : { at: half, drop: () => onPlace(what.category, group?.id ?? null, beforeId) };
    });
  }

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
        // An empty group is there to be filled; an empty "Without a group" is
        // only a place to drop a Category that leaves its group.
        const leaving = dragged !== null && "category" in dragged;
        if (group === null && shown.length === 0 && !leaving) {
          return null;
        }
        return (
          <Table.Tbody key={group?.id ?? null} {...onSection(group, inside)}>
            {groups.length > 0 && (
              <GroupRow
                group={group}
                drag={
                  group && groups.length > 1
                    ? source({ group }, group.name, draggedId === group.id)
                    : null
                }
                moveItems={
                  group && (
                    <MoveItems
                      rows={groups}
                      shown={groups}
                      id={group.id}
                      onPlace={placing ? null : (beforeId) => onPlaceGroup(group, beforeId)}
                    />
                  )
                }
                onRename={() => group && onRenameGroup(group)}
                onDelete={() => group && onDeleteGroup(group)}
              />
            )}
            {shown.map((category) => (
              <CategoryRow
                key={category.id}
                category={category}
                grouped={groups.length > 0}
                switching={bringingBack === category.id}
                drag={
                  groups.length > 0 || shown.length > 1
                    ? source({ category }, category.name, draggedId === category.id)
                    : null
                }
                landing={onRow(category, group, inside)}
                moveItems={
                  <MoveItems
                    rows={inside}
                    shown={shown}
                    id={category.id}
                    onPlace={
                      placing ? null : (beforeId) => onPlace(category, group?.id ?? null, beforeId)
                    }
                  />
                }
                onEdit={() => onEdit(category)}
                onMove={() => onMove(category)}
                onArchive={() => onArchive(category)}
                onBringBack={() => onBringBack(category)}
              />
            ))}
            {shown.length === 0 && group !== null && (
              <Table.Tr>
                <Table.Td colSpan={3} pl="xl">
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

type Dragging = ReturnType<typeof useDragging<Dragged>>;

interface GroupRowProps {
  /** Null for the Categories in no group: a heading with nothing to change. */
  group: CategoryGroup | null;
  /** Null when there is nowhere to drag it. */
  drag: ReturnType<Dragging["source"]> | null;
  moveItems: ReactNode;
  onRename: () => void;
  onDelete: () => void;
}

/**
 * The heading of one group, and what can be done with it. Coloured, larger and
 * wider than its Categories: a heading over them, not one more of them.
 */
function GroupRow({ group, drag, moveItems, onRename, onDelete }: GroupRowProps) {
  const { categories: text } = useMessages();
  return (
    <Table.Tr
      bg={group ? "var(--mantine-primary-color-light)" : "var(--mantine-color-default-hover)"}
      {...drag}
    >
      <Table.Th
        scope="rowgroup"
        fz="md"
        c={group ? "var(--mantine-primary-color-light-color)" : "dimmed"}
      >
        <Group gap="xs">
          {drag && <Grip />}
          <span>{group?.name ?? text.noGroup}</span>
        </Group>
      </Table.Th>
      <Table.Td visibleFrom={WIDE} />
      <Table.Td ta="right">
        {group && (
          <RowMenu label={text.actionsForGroup(group.name)}>
            <Menu.Item onClick={onRename}>{text.renameGroupAction}</Menu.Item>
            {moveItems}
            <Menu.Item onClick={onDelete}>{text.deleteGroupAction}</Menu.Item>
          </RowMenu>
        )}
      </Table.Td>
    </Table.Tr>
  );
}

interface CategoryRowProps {
  category: Category;
  /** Under the heading of a group, or of "Without a group". */
  grouped: boolean;
  /** Being brought back. */
  switching: boolean;
  /** Null when there is nowhere to drag it. */
  drag: ReturnType<Dragging["source"]> | null;
  landing: ReturnType<Dragging["target"]>;
  moveItems: ReactNode;
  onEdit: () => void;
  onMove: () => void;
  onArchive: () => void;
  onBringBack: () => void;
}

/** One Category in the list: what it is for, and what can be done with it. */
function CategoryRow({
  category,
  grouped,
  switching,
  drag,
  landing,
  moveItems,
  onEdit,
  onMove,
  onArchive,
  onBringBack,
}: CategoryRowProps) {
  const { categories: text } = useMessages();
  return (
    <Table.Tr {...drag} {...landing} style={{ ...drag?.style, ...landing.style }}>
      <Table.Td {...(grouped && { pl: "xl" })}>
        <Group gap="xs">
          {drag && <Grip />}
          <Text inherit fw={500}>
            {category.name}
          </Text>
          {category.kind !== "spending" && (
            <Badge variant="light" size="sm" miw="max-content">
              {text.kinds[category.kind]}
            </Badge>
          )}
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
          <Menu.Item onClick={onMove}>{text.moveAction}</Menu.Item>
          {moveItems}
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
