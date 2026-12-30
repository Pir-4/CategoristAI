// What the lists the User puts in order share: the Accounts, the Category
// Groups, and the Categories within one. The order is the backend's; a move is
// said by the row to stand before, as `PUT …/place` takes it, null for last.

import { Box, Menu } from "@mantine/core";
import { type DragEvent, useState } from "react";
import { useMessages } from "../i18n";
import { WIDE } from "./tables";

interface Row {
  id: string;
}

/** What stands right after a row, or null for the last one. */
export function after(rows: Row[], id: string): string | null {
  return rows[rows.findIndex((row) => row.id === id) + 1]?.id ?? null;
}

/** The rows with `moved` right before the row `beforeId`, or last, as the backend will list them. */
export function placed<R extends Row>(rows: R[], moved: R, beforeId: string | null): R[] {
  const others = rows.filter((row) => row.id !== moved.id);
  const index = others.findIndex((row) => row.id === beforeId);
  return index === -1
    ? [...others, moved]
    : [...others.slice(0, index), moved, ...others.slice(index)];
}

/** Whether a row of this list would stay where it is. */
export function staysAt(rows: Row[], id: string, beforeId: string | null): boolean {
  return rows.some((row) => row.id === id) && (beforeId === id || beforeId === after(rows, id));
}

interface MoveItemsProps {
  /** The whole list, with what the page leaves out, such as an archived Category. */
  rows: Row[];
  /** Those of them on the page, in the same order: a step goes past the next one seen. */
  shown: Row[];
  id: string;
  /** Null while a move is being saved. */
  onPlace: ((beforeId: string | null) => void) | null;
}

/** The menu's way to do what dragging does, for a keyboard and a phone. */
export function MoveItems({ rows, shown, id, onPlace }: MoveItemsProps) {
  const { arranging: text } = useMessages();
  const index = shown.findIndex((row) => row.id === id);
  const previous = shown[index - 1];
  const next = shown[index + 1];
  if (!previous && !next) {
    return null;
  }
  return (
    <>
      <Menu.Item
        disabled={!previous || !onPlace}
        onClick={() => previous && onPlace?.(previous.id)}
      >
        {text.up}
      </Menu.Item>
      <Menu.Item
        disabled={!next || !onPlace}
        onClick={() => next && onPlace?.(after(rows, next.id))}
      >
        {text.down}
      </Menu.Item>
    </>
  );
}

type Half = "top" | "bottom";

/** Where a dragged row would land: at an edge of the element under the pointer, or in it. */
interface Landing {
  at: Half | "inside";
  /** Puts it there. */
  drop: () => void;
}

const LINE = "3px 0 var(--mantine-primary-color-filled)";
// Above its neighbours, whose backgrounds would cover the line.
const ABOVE = { position: "relative", zIndex: 1 } as const;
const MARKS = {
  top: { ...ABOVE, boxShadow: `0 -${LINE}` },
  bottom: { ...ABOVE, boxShadow: `0 ${LINE}` },
  inside: { outline: "2px dashed var(--mantine-primary-color-filled)", outlineOffset: -2 },
};

/** Dragging rows with the browser's own events; `S` is what is dragged. Not `enabled` while a move is saved. */
export function useDragging<S>(enabled: boolean) {
  const [dragged, setDragged] = useState<S | null>(null);
  const [over, setOver] = useState<{ key: string; at: Landing["at"] } | null>(null);

  function end() {
    setDragged(null);
    setOver(null);
  }

  return {
    dragged,

    /** For the element that is picked up. */
    source: (item: S, name: string, isDragged: boolean) => ({
      draggable: enabled,
      onDragStart: (event: DragEvent) => {
        event.dataTransfer.effectAllowed = "move";
        // Firefox starts no drag without data.
        event.dataTransfer.setData("text/plain", name);
        // Later: Chrome gives up a drag when the page changes as it starts.
        setTimeout(() => setDragged(item));
      },
      onDragEnd: end,
      style: { cursor: "grab", opacity: isDragged ? 0.4 : 1 },
    }),

    /**
     * For an element something can be dropped on. `landing` says where it goes
     * by the half the pointer is in, or null when this is no place for it: an
     * element around this one is asked then.
     */
    target: (key: string, landing: (dragged: S, half: Half) => Landing | null) => {
      if (!enabled || dragged === null) {
        return { style: {} };
      }
      const landingOf = (event: DragEvent) => {
        const { top, height } = event.currentTarget.getBoundingClientRect();
        return landing(dragged, event.clientY < top + height / 2 ? "top" : "bottom");
      };
      return {
        onDragOver: (event: DragEvent) => {
          const found = landingOf(event);
          if (!found) {
            setOver((last) => (last?.key === key ? null : last));
            return;
          }
          // The browser refuses a drop unless told otherwise.
          event.preventDefault();
          event.stopPropagation();
          setOver((last) =>
            last?.key === key && last.at === found.at ? last : { key, at: found.at },
          );
        },
        onDragLeave: (event: DragEvent) => {
          // Moving between the cells of one row is not leaving it.
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
            setOver((last) => (last?.key === key ? null : last));
          }
        },
        onDrop: (event: DragEvent) => {
          const found = landingOf(event);
          if (!found) {
            return;
          }
          event.preventDefault();
          event.stopPropagation();
          // Here too: the row moves away, and one that is gone gets no `dragend`.
          end();
          found.drop();
        },
        style: over?.key === key ? MARKS[over.at] : {},
      };
    },
  };
}

/** Six dots: this row can be picked up. Not on a phone, where the menu moves it. */
export function Grip() {
  return (
    <Box c="dimmed" lh={0} visibleFrom={WIDE}>
      <svg width="10" height="16" fill="currentColor" aria-hidden="true">
        {[3, 8, 13].flatMap((y) =>
          [2, 8].map((x) => <circle key={`${x} ${y}`} cx={x} cy={y} r="1.5" />),
        )}
      </svg>
    </Box>
  );
}
