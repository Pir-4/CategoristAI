import { Pagination, Stack } from "@mantine/core";
import { type ReactNode, useState } from "react";
import { useMessages } from "../i18n";

interface PagedProps<T> {
  items: T[];
  size: number;
  children: (visible: T[]) => ReactNode;
}

/** A long list a page at a time: only the visible items are drawn. */
export function Paged<T>({ items, size, children }: PagedProps<T>) {
  const { pages: text } = useMessages();
  const [page, setPage] = useState(1);
  const total = Math.ceil(items.length / size);
  // The list may have become shorter since the page was turned.
  const current = Math.max(1, Math.min(page, total));

  return (
    <Stack gap="sm">
      {children(items.slice((current - 1) * size, current * size))}
      <Pagination
        size="sm"
        total={total}
        value={current}
        onChange={setPage}
        hideWithOnePage
        getControlProps={(control) => ({
          "aria-label": control === "next" ? text.next : text.previous,
        })}
      />
    </Stack>
  );
}
