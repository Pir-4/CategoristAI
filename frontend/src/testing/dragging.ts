// Dragging in jsdom, which has none: the browser's events are sent by hand, and
// what the page answers to them decides, as it does in a browser.

import { createEvent, fireEvent, screen, waitFor } from "@testing-library/react";

type Role = "cell" | "rowheader";

function rowOf(role: Role, name: string): HTMLElement {
  const cells = screen.getAllByRole(role, { name: new RegExp(`^${name}`) });
  return cells[0]?.closest("tr") as HTMLElement;
}

/** Picks up the row with this cell or heading, once the page lets it be dragged. */
export async function pickUp(role: Role, name: string) {
  await waitFor(() => {
    if (!rowOf(role, name)?.draggable) {
      throw new Error(`${name} cannot be dragged`);
    }
  });
  const dataTransfer = { setData: () => {} };
  fireEvent.dragStart(rowOf(role, name), { dataTransfer });
  // The page takes note of it a moment later, and fades the row.
  await waitFor(() => {
    if (rowOf(role, name).style.opacity === "1") {
      throw new Error(`${name} was not picked up`);
    }
  });
  return {
    /**
     * Drops it on a row, on the upper or the lower half of it. Returns whether
     * the page takes it there, which a browser asks before it lets go.
     */
    dropOn(target: Role, on: string, half: "top" | "bottom" = "bottom") {
      const row = rowOf(target, on);
      const { top, height } = row.getBoundingClientRect();
      function send(type: "dragOver" | "drop") {
        const event = createEvent[type](row, { dataTransfer });
        // jsdom's event has no place of its own.
        Object.defineProperty(event, "clientY", {
          value: top + height * (half === "top" ? 0.25 : 0.75),
        });
        return !fireEvent(row, event);
      }
      return send("dragOver") && send("drop");
    },
  };
}
