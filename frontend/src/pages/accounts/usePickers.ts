import { useMediaQuery } from "@mantine/hooks";
import { useRef } from "react";

/**
 * The Category pickers of a list as they are drawn now, by the Transaction, and
 * where the focus goes after a choice in one. Not every row has a picker.
 */
export function usePickers() {
  const touch = useMediaQuery("(pointer: coarse)");
  const pickers = useRef(new Map<string, HTMLInputElement>());

  /** The first picker among the rows of these Transactions; false when none has one. */
  function focusFirst(ids: string[]): boolean {
    const id = ids.find((each) => pickers.current.has(each));
    if (id === undefined) {
      return false;
    }
    pickers.current.get(id)?.focus();
    return true;
  }

  return {
    focusFirst,
    /** The `ref` of a Transaction's picker. */
    refOf: (id: string) => (input: HTMLInputElement | null) => {
      if (input) {
        pickers.current.set(id, input);
      }
      return () => {
        pickers.current.delete(id);
      };
    },
    /** The User is done here, and the next row need not be: the focus stays, but for a touch screen. */
    leave(id: string) {
      const field = pickers.current.get(id);
      if (touch && field === document.activeElement) {
        // With the focus goes the keyboard, which lies over the list.
        field?.blur();
      }
    },
    /** To the next picker: among the rows `below`, or else to the button of the next page. */
    moveOn(id: string, below: string[], focusNextPage: () => void) {
      const field = pickers.current.get(id);
      if (field === undefined || field !== document.activeElement) {
        // A new Category took its time, and the User went on.
        return;
      }
      if (touch) {
        // The next field would bring up the keyboard, over the list.
        field.blur();
      } else if (!focusFirst(below)) {
        focusNextPage();
      }
    },
  };
}
