import { Button, Collapse, Stack, Text } from "@mantine/core";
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
 * Outside Names, those the User said are not their Accounts, are folded apart.
 *
 * In an Account's form the names containing the Account's own come before all
 * of these, seen once or filed too: "General" brings up `GBP General`. An
 * Outside Name comes up like that only with `raiseOutside`.
 */
function orderNames(
  names: TransferName[],
  accountName: string,
  raiseOutside: boolean,
): { shown: TransferName[]; folded: TransferName[]; outside: TransferName[] } {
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
  const isApart = (each: TransferName) => each.is_outside && !(raiseOutside && isNamesake(each));
  const isShown = (each: TransferName) =>
    isNamesake(each) || (!each.all_filed && (each.fits_bank_pattern || each.transfers > 1));
  const offered = ordered.filter((each) => !isApart(each));
  return {
    shown: offered.filter(isShown),
    folded: offered.filter((each) => !isShown(each)),
    outside: ordered.filter(isApart),
  };
}

interface TransferNamesProps {
  names: TransferName[];
  /** The name of the Account they are offered to. */
  accountName?: string;
  /**
   * Whether an Outside Name containing the Account's comes up by itself. For
   * a new Account: that may be the one it was waiting for. An Account that
   * exists would show it each time it is edited.
   */
  raiseOutside?: boolean;
  /** How many may be in sight, where the space is short. */
  limit?: number;
  /** One name, with what can be done with it here. */
  children: (name: TransferName) => ReactNode;
}

/** The names external transfers carry, the likeliest Aliases first and the rest folded away. */
export function TransferNames({
  names,
  accountName = "",
  raiseOutside = false,
  limit = Number.POSITIVE_INFINITY,
  children,
}: TransferNamesProps) {
  const { transferNames: text } = useMessages();
  const format = useFormat();
  const ordered = orderNames(names, accountName, raiseOutside);
  const folded = [...ordered.shown.slice(limit), ...ordered.folded];
  const row = (each: TransferName) => <Fragment key={each.name}>{children(each)}</Fragment>;

  return (
    <Stack gap="sm">
      {ordered.shown.slice(0, limit).map(row)}
      {folded.length > 0 && (
        <Fold closed={text.showMore(format.count(folded.length))} open={text.showFewer}>
          {folded.map(row)}
        </Fold>
      )}
      {ordered.outside.length > 0 && (
        <Fold
          closed={text.outside(format.count(ordered.outside.length))}
          open={text.hideOutside}
          note={text.outsideWhy}
        >
          {ordered.outside.map(row)}
        </Fold>
      )}
    </Stack>
  );
}

interface FoldProps {
  /** What the button says while the names are folded, and once they are not. */
  closed: string;
  open: string;
  note?: string;
  children: ReactNode;
}

function Fold({ closed, open, note, children }: FoldProps) {
  const [unfolded, { toggle }] = useDisclosure();
  return (
    <div>
      <Collapse expanded={unfolded}>
        <Stack gap="sm" pb="sm">
          {note && (
            <Text size="sm" c="dimmed">
              {note}
            </Text>
          )}
          {children}
        </Stack>
      </Collapse>
      <Button size="compact-sm" variant="subtle" px={0} aria-expanded={unfolded} onClick={toggle}>
        {unfolded ? open : closed}
      </Button>
    </div>
  );
}
