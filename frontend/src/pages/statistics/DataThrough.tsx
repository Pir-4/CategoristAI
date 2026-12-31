import { Text } from "@mantine/core";
import { useFormat, useMessages } from "../../i18n";
import type { Statistics } from "./queries";

/** The day the statements go through, and whose end first: past it a period only looks cheap. */
export function DataThrough({ through }: { through: Statistics["data_through"] }) {
  const { statistics: text } = useMessages();
  const format = useFormat();
  const { day, behind } = through;
  const accounts = format.list(behind.map((account) => account.name));
  if (day === null) {
    return behind.length > 0 && <Text size="sm">{text.dataUnknown(accounts)}</Text>;
  }
  return (
    <Text size="sm">
      {text.dataThrough(format.day(day))} {behind.length > 0 && text.behind(accounts)}
    </Text>
  );
}
