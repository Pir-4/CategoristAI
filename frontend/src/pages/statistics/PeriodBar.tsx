import { Title } from "@mantine/core";
import { useFormat } from "../../i18n";
import type { Statistics } from "./queries";

/** Which period the page shows. */
export function PeriodBar({ period }: Pick<Statistics, "period">) {
  const format = useFormat();
  return <Title order={3}>{format.year(period.first)}</Title>;
}
