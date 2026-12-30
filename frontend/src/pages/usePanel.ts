import { useState } from "react";

/**
 * What a panel is about, kept while it slides away. `key` is new each time it
 * opens, so a form never starts with the previous one's values.
 */
interface Panel<T> {
  opened: boolean;
  key: number;
  about: T;
}

/** A Drawer or a Modal of a page that is about one thing of its list, or about a new one. */
export function usePanel<T>(initial: T) {
  const [panel, setPanel] = useState<Panel<T>>({ opened: false, key: 0, about: initial });
  return {
    ...panel,
    open: (about: T) => setPanel(({ key }) => ({ opened: true, key: key + 1, about })),
    close: () => setPanel((last) => ({ ...last, opened: false })),
  };
}
