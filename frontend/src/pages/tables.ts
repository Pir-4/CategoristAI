// What the tables of the pages share.

/** How many rows a table shows at a time. */
export const PAGE_SIZE = 25;

/**
 * Below this a table's columns fold into the first one, so a phone never scrolls it.
 * The table of the Statistics page is the exception: see `stickyName`.
 */
export const WIDE = "md";

/** The pages break words anywhere; a heading or a figure must stay whole. */
export const whole = { whiteSpace: "nowrap" } as const;

/**
 * The first cell of a row in a table that scrolls sideways: the name stays in
 * place while the figures pass under it, so the cell needs a background. It is
 * clipped to the cell, or it would cover the borders the row shares with others.
 */
export const stickyName = {
  position: "sticky",
  left: 0,
  zIndex: 1,
  minWidth: "8.5rem",
  maxWidth: "14rem",
  whiteSpace: "normal",
  backgroundColor: "var(--mantine-color-body)",
  backgroundClip: "padding-box",
} as const;
