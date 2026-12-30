import { Pagination, Stack } from "@mantine/core";
import { type ReactNode, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { useMessages } from "../i18n";

interface PagedProps<T> {
  items: T[];
  size: number;
  /** `focusNext` puts the focus on the button of the next page, if there is one. */
  children: (visible: T[], focusNext: () => void) => ReactNode;
  /**
   * The page was turned with the keyboard and its items are drawn. The focus
   * is still on the button below them: whoever has fields up there moves it.
   */
  onKeyboardTurn?: () => void;
}

/** A long list a page at a time: only the visible items are drawn. */
export function Paged<T>({ items, size, children, onKeyboardTurn }: PagedProps<T>) {
  const { pages: text } = useMessages();
  const [page, setPage] = useState(1);
  const next = useRef<HTMLButtonElement>(null);
  const byKeyboard = useRef(false);
  const total = Math.ceil(items.length / size);
  // The list may have become shorter since the page was turned.
  const current = Math.max(1, Math.min(page, total));

  function turn(to: number) {
    flushSync(() => setPage(to));
    if (byKeyboard.current) {
      onKeyboardTurn?.();
    }
  }

  return (
    <Stack gap="sm">
      {children(items.slice((current - 1) * size, current * size), () => next.current?.focus())}
      <Pagination
        size="sm"
        total={total}
        value={current}
        // A click counts the presses of the mouse: none when a key made it.
        onClickCapture={(event) => {
          byKeyboard.current = event.detail === 0;
        }}
        onChange={turn}
        hideWithOnePage
        getControlProps={(control) => ({
          "aria-label": control === "next" ? text.next : text.previous,
          ref: control === "next" ? next : undefined,
        })}
      />
    </Stack>
  );
}
