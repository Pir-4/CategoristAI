// What the tables of the pages share.

/** How many rows a table shows at a time. */
export const PAGE_SIZE = 25;

/** Below this a table's columns fold into the first one, so a phone never scrolls it. */
export const WIDE = "md";

/** The pages break words anywhere; a heading or a figure must stay whole. */
export const whole = { whiteSpace: "nowrap" } as const;
