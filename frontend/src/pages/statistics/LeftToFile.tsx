import { Anchor, Group, Text } from "@mantine/core";
import { Link } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { leftToFilePath } from "../accounts/leftToFileView";
import { useAccounts, useLeftToFileCounts } from "../accounts/queries";
import { LoadFailed } from "../LoadFailed";

/**
 * Leads to filing what has no Category: a link for each Account in this
 * currency that has something left, whatever the period.
 */
export function LeftToFile({ currency }: { currency: string }) {
  const { statistics: text, leftToFile } = useMessages();
  const format = useFormat();
  const accounts = useAccounts();
  const counts = useLeftToFileCounts();

  if (accounts.data === undefined || counts.data === undefined) {
    const failed = [accounts, counts].filter((query) => query.isError);
    const [first] = failed;
    return first?.error ? (
      <LoadFailed
        title={leftToFile.countFailed}
        error={first.error}
        retrying={failed.some((query) => query.isFetching)}
        onRetry={() => {
          for (const query of failed) {
            query.refetch();
          }
        }}
      />
    ) : null;
  }

  const { data: countOf } = counts;
  const left = accounts.data.filter(
    (account) => account.currency === currency && (countOf.get(account.id) ?? 0) > 0,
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
