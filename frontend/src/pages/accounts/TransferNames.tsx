import { Button, Collapse, Stack } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { Fragment, type ReactNode } from "react";
import { useFormat, useMessages } from "../../i18n";
import type { TransferName } from "./queries";

/**
 * The names in the order the User should read them, and the ones to fold away.
 *
 * First those spelled like the bank's pockets, then the most frequent. Folded
 * are the names with nothing left to file, and those seen once: mostly people
 * paid a single time. A pocket's name seen once stays in sight, as it is its
 * spelling that says whose it is, not how often it comes.
 *
 * In an Account's form the names containing the Account's own come before all
 * of these, seen once or filed too: "General" brings up `GBP General`.
 */
function orderNames(
  names: TransferName[],
  accountName: string,
): { shown: TransferName[]; folded: TransferName[] } {
  const typed = accountName.trim().toLowerCase();
  const isNamesake = (each: TransferName) =>
    typed !== "" && each.name.toLowerCase().includes(typed);
  const ordered = [...names].sort(
    (one, other) =>
      Number(isNamesake(other)) - Number(isNamesake(one)) ||
      Number(other.fits_bank_pattern) - Number(one.fits_bank_pattern) ||
      other.transfers - one.transfers ||
      one.name.localeCompare(other.name),
  );
  const isShown = (each: TransferName) =>
    isNamesake(each) || (!each.all_filed && (each.fits_bank_pattern || each.transfers > 1));
  return {
    shown: ordered.filter(isShown),
    folded: ordered.filter((each) => !isShown(each)),
  };
}

interface TransferNamesProps {
  names: TransferName[];
  /** The name of the Account they are offered to. */
  accountName?: string;
  /** How many may be in sight, where the space is short. */
  limit?: number;
  /** One name, with what can be done with it here. */
  children: (name: TransferName) => ReactNode;
}

/** The names external transfers carry, the likeliest Aliases first and the rest folded away. */
export function TransferNames({
  names,
  accountName = "",
  limit = Number.POSITIVE_INFINITY,
  children,
}: TransferNamesProps) {
  const { transferNames: text } = useMessages();
  const format = useFormat();
  const [unfolded, { toggle }] = useDisclosure();
  const ordered = orderNames(names, accountName);
  const shown = ordered.shown.slice(0, limit);
  const folded = [...ordered.shown.slice(limit), ...ordered.folded];
  const row = (each: TransferName) => <Fragment key={each.name}>{children(each)}</Fragment>;

  return (
    <Stack gap="sm">
      {shown.map(row)}
      {folded.length > 0 && (
        <>
          <Collapse expanded={unfolded}>
            <Stack gap="sm">{folded.map(row)}</Stack>
          </Collapse>
          <div>
            <Button
              size="compact-sm"
              variant="subtle"
              px={0}
              aria-expanded={unfolded}
              onClick={toggle}
            >
              {unfolded ? text.showFewer : text.showMore(format.count(folded.length))}
            </Button>
          </div>
        </>
      )}
    </Stack>
  );
}
