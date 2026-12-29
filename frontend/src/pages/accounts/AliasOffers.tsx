import { Button, Group, Stack, Text } from "@mantine/core";
import { useFormat, useMessages } from "../../i18n";
import { LoadFailed } from "../LoadFailed";
import { type Account, useTransferNames } from "./queries";
import { TransferNames } from "./TransferNames";

/** Names in sight: the buttons under the form stay within reach. */
const SHOWN = 5;

interface AliasOffersProps {
  /** The Account being edited, or null for a new one. */
  account: Account | null;
  /** Its name as typed. */
  accountName: string;
  /** The Aliases in the field now. */
  aliases: string[];
  /** How the bank would spell this Account, when it has a convention for that. */
  guess: { bank: string; alias: string } | null;
  onAdd: (alias: string) => void;
}

/**
 * Aliases to add with a click: the names the User's statements carry, or, when
 * they hold none to offer, a guess by the bank's own pattern.
 */
export function AliasOffers({ account, accountName, aliases, guess, onAdd }: AliasOffersProps) {
  const { accountForm: text, transferNames } = useMessages();
  const format = useFormat();
  const names = useTransferNames(null);

  if (names.isPending) {
    return null;
  }
  const offered = (names.data ?? []).filter(
    (each) =>
      each.can_be_alias &&
      // An Account's own statement never names it as the other end.
      each.account_ids.some((id) => id !== account?.id) &&
      // Already in the field, or caught by one that is: matching is by part of
      // the text (the backend's `internal_transfers`).
      !aliases.some((alias) => each.name.includes(alias)),
  );

  return (
    <>
      {names.error && (
        <LoadFailed
          title={transferNames.loadFailed}
          error={names.error}
          retrying={names.isFetching}
          onRetry={() => names.refetch()}
        />
      )}
      {offered.length > 0 && (
        <Stack gap="xs">
          <Text size="sm">{text.namesFound}</Text>
          <TransferNames names={offered} accountName={accountName} limit={SHOWN}>
            {({ name, transfers }) => (
              <Group justify="space-between" gap="xs" wrap="nowrap">
                <Text size="sm" style={{ overflowWrap: "anywhere" }}>
                  {name}{" "}
                  <Text span size="xs" c="dimmed">
                    {transferNames.transfers(format.count(transfers))}
                  </Text>
                </Text>
                <Button
                  size="compact-sm"
                  variant="light"
                  miw="max-content"
                  aria-label={text.addAlias(name)}
                  onClick={() => onAdd(name)}
                >
                  {text.addName}
                </Button>
              </Group>
            )}
          </TransferNames>
        </Stack>
      )}
      {offered.length === 0 && guess && !aliases.includes(guess.alias) && (
        <Group gap="xs">
          <Text size="sm">{text.probablyCalled(guess.bank)}</Text>
          <Button size="compact-sm" variant="light" onClick={() => onAdd(guess.alias)}>
            {text.addAlias(guess.alias)}
          </Button>
        </Group>
      )}
    </>
  );
}
