import { Drawer } from "@mantine/core";
import type { RefObject } from "react";
import type { Schemas } from "../../api";
import { useMessages } from "../../i18n";
import { SplitPanel } from "./SplitPanel";

interface SplitDrawerProps {
  opened: boolean;
  /** New each time it opens: `usePanel`'s. */
  panelKey: number;
  /** The transfer it was opened from, as it now stands; null until the first one. */
  transfer: Schemas["TransactionResponse"] | null;
  currency: Schemas["Currency"];
  onClose: () => void;
  /** The button it was opened with, for the focus to come back to. */
  openedWith: RefObject<HTMLElement | null>;
  /** Its name in a `Drawer.Stack`, where it opens over another one. */
  stackId?: string;
}

/** The purchases of a transfer beside the list it is in. */
export function SplitDrawer({
  opened,
  panelKey,
  transfer,
  currency,
  onClose,
  openedWith,
  stackId,
}: SplitDrawerProps) {
  const { split: text } = useMessages();
  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      title={text.title}
      // By hand: a field of the panel has the focus before Mantine looks
      // where it was, and it would be sent back into the closed panel.
      returnFocus={false}
      onExitTransitionEnd={() => openedWith.current?.focus()}
      // Light enough to keep reading the list beside the panel.
      overlayProps={{ backgroundOpacity: 0.15 }}
      {...(stackId !== undefined && { stackId })}
    >
      {transfer && (
        <SplitPanel key={panelKey} transfer={transfer} currency={currency} onDone={onClose} />
      )}
    </Drawer>
  );
}
