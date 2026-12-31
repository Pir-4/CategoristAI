import { Anchor, Group, Text } from "@mantine/core";
import { Link } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { leftToFilePath } from "../accounts/leftToFileView";
import { useAccounts, useLeftToFileCounts } from "../accounts/queries";
import { ListsFailed } from "../LoadFailed";

interface LeftToFileProps {
  currency: string;
  /** The Accounts switched off: what they have left is not in the figures either. */
  hiddenAccounts: string[];
}

/**
 * Leads to filing what has no Category: a link for each Account shown, in this
 * currency, that has something left, whatever the period.
 */
export function LeftToFile({ currency, hiddenAccounts }: LeftToFileProps) {
  const { statistics: text, leftToFile } = useMessages();
  const format = useFormat();
  const accounts = useAccounts();
  const counts = useLeftToFileCounts();

  if (accounts.data === undefined || counts.data === undefined) {
    return <ListsFailed title={leftToFile.countFailed} queries={[accounts, counts]} />;
  }

  const { data: countOf } = counts;
  const left = accounts.data.filter(
    (account) =>
      account.currency === currency &&
      !hiddenAccounts.includes(account.id) &&
      (countOf.get(account.id) ?? 0) > 0,
  );
  if (left.length === 0) {
    return null;
  }
  return (
    <Group gap="sm">
      <Text>{text.fileRest}</Text>
      {left.map((account) => (
        <Anchor key={account.id} component={Link} to={leftToFilePath(account.id)}>
          {text.leftOn(account.name, format.count(countOf.get(account.id) ?? 0))}
        </Anchor>
      ))}
    </Group>
  );
}
