import { Center, List, Loader, Stack, Table, Text, Title } from "@mantine/core";
import { useFormat, useMessages } from "../../i18n";
import { LoadFailed } from "../LoadFailed";
import { WIDE, whole } from "../tables";
import { MonthPace } from "./MonthPace";
import { type Comparison, useComparison } from "./queries";
import type { StatisticsView } from "./view";

/** What differs in a month from a Typical Month. It reads its own answer, and its failure leaves the page be. */
export function MonthComparison({ view }: { view: StatisticsView }) {
  const { comparison: text } = useMessages();
  const comparison = useComparison(view);
  const { data } = comparison;
  return (
    <Stack component="section" gap="sm" aria-label={text.title}>
      <Title order={3}>{text.title}</Title>
      {/* Over an answer read before, too: it may be old. */}
      {comparison.error && (
        <LoadFailed
          title={text.loadFailed}
          error={comparison.error}
          retrying={comparison.isFetching}
          onRetry={() => comparison.refetch()}
        />
      )}
      {comparison.isPending && (
        <Center py="md">
          <Loader />
        </Center>
      )}
      {data && (
        <Stack gap="sm" aria-busy={comparison.isPlaceholderData}>
          <ComparedTo comparison={data} />
          <MonthPace comparison={data} />
          <Differences comparison={data} />
          <LeftOutMonths months={data.left_out} />
        </Stack>
      )}
    </Stack>
  );
}

/** Which months and days the figures below are of. */
function ComparedTo({ comparison }: { comparison: Comparison }) {
  const { comparison: text } = useMessages();
  const format = useFormat();
  const { month, compared_to, compared_with, full_months, through } = comparison;
  const name = format.month(month.first);
  const full = format.count(full_months.length);
  const [other] = compared_with;
  if (compared_to === "nothing" || !other || through === null) {
    return <Text>{comparison.waits_for_data ? text.waits(name) : text.nothing(name)}</Text>;
  }
  return (
    <Text>
      {compared_to === "typical_month"
        ? text.typical(name, full)
        : text.previous(name, format.month(other.first), full)}{" "}
      {through !== month.last && text.sameDays(format.period(month.first, through))}
    </Text>
  );
}

/** All of the spending, then the Categories, the largest difference first, as the backend lists them. */
function Differences({ comparison }: { comparison: Comparison }) {
  const { comparison: text, statistics, categories } = useMessages();
  const format = useFormat();
  const { month, through, currency, spending, changes, compared_to: against } = comparison;
  if (currency === null || spending === null || through === null || against === "nothing") {
    return null;
  }
  return (
    <>
      <Table style={{ fontVariantNumeric: "tabular-nums" }} aria-label={text.title}>
        <Table.Thead style={whole}>
          <Table.Tr>
            <Table.Th scope="col">{statistics.category}</Table.Th>
            <Table.Th scope="col" ta="right" visibleFrom={WIDE}>
              {/* Not all of a month in progress, which the table above has. */}
              {through === month.last
                ? format.month(month.first)
                : format.daysAndMonth(month.first, through)}
            </Table.Th>
            <Table.Th scope="col" ta="right" visibleFrom={WIDE}>
              {text.against[against]}
            </Table.Th>
            <Table.Th scope="col" ta="right">
              {text.difference}
            </Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          <DifferenceRow
            name={statistics.spent}
            figures={spending}
            against={against}
            currency={currency}
            heading
          />
          {changes.map((change) => (
            <DifferenceRow
              key={change.category_id}
              name={change.name}
              // More of these is not more spent.
              {...(change.kind !== "spending" && { mark: categories.kinds[change.kind] })}
              figures={change}
              against={against}
              currency={currency}
            />
          ))}
        </Table.Tbody>
      </Table>
      {changes.length === 0 && <Text c="dimmed">{text.asUsual}</Text>}
    </>
  );
}

interface DifferenceRowProps {
  name: string;
  mark?: string;
  figures: NonNullable<Comparison["spending"]>;
  against: Exclude<Comparison["compared_to"], "nothing">;
  currency: string;
  heading?: boolean;
}

function DifferenceRow({
  name,
  mark,
  figures,
  against,
  currency,
  heading = false,
}: DifferenceRowProps) {
  const { comparison: text } = useMessages();
  const format = useFormat();
  const amount = format.money(figures.amount, currency);
  const usual = format.money(figures.usual, currency);
  const weight = heading ? 600 : 400;
  return (
    <Table.Tr fw={weight} {...(heading && { bg: "var(--mantine-color-default-hover)" })}>
      <Table.Th scope="row" fw={weight}>
        {name}
        {mark && (
          <Text span size="sm" c="dimmed">
            {" "}
            {mark}
          </Text>
        )}
        <Text size="sm" fw={400} c="dimmed" hiddenFrom={WIDE}>
          {amount}, {text.beside[against](usual)}
        </Text>
      </Table.Th>
      <Table.Td ta="right" style={whole} visibleFrom={WIDE}>
        {amount}
      </Table.Td>
      <Table.Td ta="right" style={whole} visibleFrom={WIDE}>
        {usual}
      </Table.Td>
      <Table.Td ta="right" style={whole}>
        {format.difference(figures.difference, currency)}
      </Table.Td>
    </Table.Tr>
  );
}

/** Each reason once, with the months it holds for: a new Account leaves out many at a time. */
function LeftOutMonths({ months }: { months: Comparison["left_out"] }) {
  const { comparison: text } = useMessages();
  const format = useFormat();
  const byReason = new Map<string, string[]>();
  for (const { first, reason, accounts } of months) {
    const why = text.reasons[reason](format.list(accounts.map((account) => account.name)));
    byReason.set(why, [...(byReason.get(why) ?? []), format.month(first)]);
  }
  if (byReason.size === 0) {
    return null;
  }
  return (
    <div>
      <Text size="sm">{text.leftOut}</Text>
      <List size="sm">
        {[...byReason].map(([why, names]) => (
          <List.Item key={why}>
            {format.list(names)} — {why}
          </List.Item>
        ))}
      </List>
    </div>
  );
}
