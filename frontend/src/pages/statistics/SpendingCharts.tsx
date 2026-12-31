import {
  Anchor,
  Box,
  ColorSwatch,
  Group,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { useRef } from "react";
import { Link, useNavigate } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { type CategoryGroup, useCategories, useCategoryGroups } from "../categories/queries";
import { ListsFailed } from "../LoadFailed";
import { ChartFrame, SpendingColumns, SpendingRing } from "./ChartFrame";
import { type Part, partsOf } from "./chartParts";
import { coloursOf } from "./colours";
import { columnName, periodName } from "./periodNames";
import type { Statistics } from "./queries";
import { type Parts, useStatisticsView } from "./view";

/**
 * What spending is made of, as a ring for the period and a column for each of
 * its columns: the figures of the table, drawn.
 */
export function SpendingCharts({ statistics }: { statistics: Statistics }) {
  const messages = useMessages();
  const { charts: text } = messages.statistics;
  const format = useFormat();
  const navigate = useNavigate();
  const { parts: chosen, chooseParts, partsPath } = useStatisticsView();
  const categories = useCategories();
  const groups = useCategoryGroups();
  const heading = useRef<HTMLHeadingElement>(null);

  const { period, columns, currency, spending } = statistics;
  if (currency === null || spending.total === null) {
    return null;
  }
  // The colours need every Category, and not only those with a figure.
  if (categories.data === undefined || groups.data === undefined) {
    return <ListsFailed title={text.listsFailed} queries={[categories, groups]} />;
  }

  const shown = partsShown(chosen, groups.data);
  const opened = typeof shown === "object" ? shown.group : undefined;
  const noGroup = messages.categories.noGroup;
  const parts = partsOf(spending, shown, coloursOf(categories.data, groups.data), noGroup);
  const inRing = parts.filter((part) => Number(part.total) > 0);
  const belowZero = parts.filter((part) => Number(part.total) < 0);
  // Of what is shown. The backend adds up, the page never does.
  const { total } =
    opened === undefined
      ? spending
      : (spending.groups.find((group) => group.group_id === opened) ?? { total: null });

  function open(part: Part) {
    if (part.opens) {
      navigate(partsPath(part.opens));
    }
  }

  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <Title order={4} ref={heading} tabIndex={-1}>
          {opened === undefined
            ? text.title
            : text.titleOf(groups.data.find((group) => group.id === opened)?.name ?? noGroup)}
        </Title>
        {groups.data.length > 0 && (
          <SegmentedControl
            aria-label={text.parts}
            data={[
              { value: "groups", label: text.groups },
              { value: "categories", label: text.categories },
            ]}
            // Inside one group it is neither: both lead out of it.
            value={typeof shown === "string" ? shown : ""}
            onChange={(value) => value && chooseParts(value)}
          />
        )}
      </Group>

      {parts.length === 0 ? (
        <Text c="dimmed">{text.nothing}</Text>
      ) : (
        <>
          {/* One for both charts, and the way into a group for a keyboard. */}
          <Group gap="md" role="group" aria-label={text.legend} style={{ rowGap: 4 }}>
            {parts.map((part) => (
              <Group key={part.key} gap={6} wrap="nowrap">
                <ColorSwatch color={part.colour} size={12} withShadow={false} />
                {part.opens ? (
                  <Anchor
                    component={Link}
                    to={partsPath(part.opens)}
                    size="sm"
                    // This link goes away with the groups.
                    onClick={() => heading.current?.focus()}
                  >
                    {part.name}
                  </Anchor>
                ) : (
                  <Text size="sm">{part.name}</Text>
                )}
              </Group>
            ))}
          </Group>
          <ChartFrame height={260}>
            <SimpleGrid cols={{ base: 1, md: 2 }}>
              {inRing.length > 0 && total !== null && (
                <Box component="figure" m={0} aria-label={text.ring(periodName(period, format))}>
                  <SpendingRing parts={inRing} total={total} currency={currency} onOpen={open} />
                </Box>
              )}
              <Box component="figure" m={0} aria-label={text.columns(periodName(period, format))}>
                <SpendingColumns
                  parts={parts}
                  columns={columns.map((column) => columnName(period.scale, column, format))}
                  currency={currency}
                  onOpen={open}
                />
              </Box>
            </SimpleGrid>
          </ChartFrame>
          {belowZero.length > 0 && (
            <Text size="sm">
              {text.notInRing}{" "}
              {belowZero
                .map((part) => `${part.name} (${format.money(part.total ?? "0", currency)})`)
                .join(", ")}
            </Text>
          )}
        </>
      )}
    </Stack>
  );
}

/** What the address asks for, where there is such a thing: without groups there are only Categories. */
function partsShown(chosen: Parts, groups: CategoryGroup[]): Parts {
  if (groups.length === 0) {
    return "categories";
  }
  // A bookmark outlives a deleted group.
  const isGone =
    typeof chosen === "object" &&
    chosen.group !== null &&
    !groups.some((group) => group.id === chosen.group);
  return isGone ? "groups" : chosen;
}
