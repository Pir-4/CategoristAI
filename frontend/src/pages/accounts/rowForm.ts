import { useState } from "react";

/**
 * A form that takes the place of a button in a row of the history. Once it
 * closes, the button takes the focus back, unless the User went on elsewhere.
 */
export function useRowForm() {
  const [isOpen, setIsOpen] = useState(false);
  const [takesFocus, setTakesFocus] = useState(false);
  return {
    isOpen,
    /** For the button's `autoFocus`: the form took the focus with it. */
    takesFocus,
    open: () => setIsOpen(true),
    /** `hadFocus` is false when the User is elsewhere on the page by now. */
    close: (hadFocus: boolean) => {
      setTakesFocus(hadFocus);
      setIsOpen(false);
    },
  };
}

/** While the form was being saved the User may have gone on, to a Category for one. */
export function hasFocus(form: HTMLFormElement | null | undefined): boolean {
  const at = document.activeElement;
  // On nothing: the button was disabled meanwhile, which takes the focus off it.
  return at === null || at === document.body || !!form?.contains(at);
}
