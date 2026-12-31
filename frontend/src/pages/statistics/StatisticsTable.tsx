import { Anchor, Table, Text } from "@mantine/core";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { stickyName, whole } from "../tables";
import { COLUMN_SCALE, columnName, periodName } from "./periodNames";
import type { Column, KindLines, Line, Statistics } from "./queries";
import { type Scale, useStatisticsView } from "./view";

/**
 * Categories down, the period's columns across. The one table that a phone
 * scrolls sideways: a period does not fold, so the names stay in place instead.
 */
export function StatisticsTable({ statistics }: { statistics: Statistics }) {
  const { statistics: text } = useMessages();
  const format = useFormat();
  const { period, columns, currency, income, interest, spending, savings, not_filed } = statistics;
  if (currency === null) {
    return null;
  }
  return (
    <Table.ScrollContainer minWidth={0} type="native">
      <Table
        horizontalSpacing="xs"
        style={{ fontVariantNumeric: "tabular-nums" }}
        aria-label={text.table(periodName(period, format), currency)}
      >
        <Table.Thead style={whole}>
          <Table.Tr>
            <Table.Th scope="col" style={stickyName}>
              {text.category}
            </Table.Th>
            {columns.map((column) => (
              <ColumnHeading key={column.first} scale={period.scale} column={column} />
            ))}
            <Table.Th scope="col" ta="right">
              {text.total}
            </Table.Th>
          </Table.Tr>
        </Table.Thead>
        <KindBody title={text.earned} lines={income} currency={currency} interest={interest} />
        <KindBody title={text.spent} lines={spending} currency={currency} />
        <KindBody title={text.saved} lines={savings} currency={currency} />
        <NotFiledBody lines={not_filed} currency={currency} />
      </Table>
    </Table.ScrollContainer>
  );
}

/** Leads to a closer look at its days, where there is one and something to see. */
function ColumnHeading({ scale, column }: { scale: Scale; column: Column }) {
  const format = useFormat();
  const { periodPath } = useStatisticsView();
  const name = columnName(scale, column, format);
  const closer = COLUMN_SCALE[scale];
  return (
    <Table.Th scope="col" ta="right">
      {closer && column.has_data ? (
        <Anchor component={Link} to={periodPath(closer, column.first)} inherit>
          {name}
        </Anchor>
      ) : (
        name
      )}
    </Table.Th>
  );
}

interface KindBodyProps {
  /** What the total of the Kind is called. */
  title: string;
  lines: KindLines;
  currency: string;
  /** Income that has no Category; in the total already. */
  interest?: Line;
}

/** The Categories of one Kind under their groups, and their total. Nothing for a Kind without any. */
function KindBody({ title, lines, currency, interest }: KindBodyProps) {
  const { categories: text, statistics } = useMessages();
  const withInterest = interest !== undefined && !isNothing(interest.total);
  if (lines.groups.length === 0 && !withInterest) {
    return null;
  }
  // A User without groups sees a plain list.
  const grouped = lines.groups.some((group) => group.group_id !== null);
  return (
    <Table.Tbody>
      {lines.groups.flatMap((group) => [
        grouped && (
          <Row
            key={group.group_id ?? "none"}
            name={group.name ?? text.noGroup}
            line={group}
            currency={currency}
            heading
          />
        ),
        ...group.categories.map((category) => (
          <Row
            key={category.category_id}
            name={category.name}
            line={category}
            currency={currency}
            indented={grouped}
          />
        )),
      ])}
      {withInterest && <Row name={statistics.interest} line={interest} currency={currency} />}
      <Row name={title} line={lines} currency={currency} heading />
    </Table.Tbody>
  );
}

/** Money without a Category, what came in apart from what went out. In no total. */
function NotFiledBody({ lines, currency }: { lines: Statistics["not_filed"]; currency: string }) {
  const { statistics: text } = useMessages();
  const { money_in, money_out } = lines;
  return (
    <Table.Tbody>
      {!isNothing(money_in.total) && (
        <Row name={text.notFiledIn} line={money_in} currency={currency} />
      )}
      {!isNothing(money_out.total) && (
        <Row name={text.notFiledOut} line={money_out} currency={currency} />
      )}
    </Table.Tbody>
  );
}

function isNothing(figure: string | null): boolean {
  return figure === null || Number(figure) === 0;
}

interface RowProps {
  name: string;
  line: Line;
  currency: string;
  /** A group or a total: it stands out from the rows it adds up. */
  heading?: boolean;
  indented?: boolean;
}

function Row({ name, line, currency, heading = false, indented = false }: RowProps) {
  const format = useFormat();
  const weight = heading ? 600 : 400;
  // Opaque, or the figures would show through the name as they pass under it.
  const background = heading ? "var(--mantine-color-default-hover)" : "var(--mantine-color-body)";
  return (
    <Table.Tr bg={background} fw={weight}>
      <Table.Th
        scope="row"
        fw={weight}
        bg={background}
        {...(indented && { pl: "lg" })}
        style={stickyName}
      >
        {name}
      </Table.Th>
      {line.figures.map((figure, index) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: a figure is known by its column alone.
        <Cell key={index} figure={figure}>
          {figure !== null && format.amount(figure)}
        </Cell>
      ))}
      <Cell figure={line.total}>{line.total !== null && format.money(line.total, currency)}</Cell>
    </Table.Tr>
  );
}

/** One figure. Without data it is empty, and nothing spent is a zero. */
function Cell({ figure, children }: { figure: string | null; children: ReactNode }) {
  return (
    <Table.Td ta="right" style={whole}>
      {isNothing(figure) ? (
        <Text span inherit c="dimmed">
          {children}
        </Text>
      ) : (
        children
      )}
    </Table.Td>
  );
}
