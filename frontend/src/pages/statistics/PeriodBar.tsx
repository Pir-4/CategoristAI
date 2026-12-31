import { ActionIcon, Anchor, Group, SegmentedControl, Title } from "@mantine/core";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { periodName } from "./periodNames";
import type { Statistics } from "./queries";
import { SCALES, useStatisticsView } from "./view";

/** Which period the page shows, and the ways to another one. */
export function PeriodBar({ period }: Pick<Statistics, "period">) {
  const { statistics: text } = useMessages();
  const format = useFormat();
  const { view, chooseScale, periodPath } = useStatisticsView();
  const { scale, previous, next } = period;
  const name = periodName(period, format);
  return (
    <Group justify="space-between">
      <Group gap="xs">
        <Turn label={text.previous[scale]} to={previous && periodPath(scale, previous)}>
          ‹
        </Turn>
        <Title order={3} aria-live="polite">
          {/* Russian writes a month in lower case, but not at the head of a page. */}
          {name.charAt(0).toUpperCase() + name.slice(1)}
        </Title>
        <Turn label={text.next[scale]} to={next && periodPath(scale, next)}>
          ›
        </Turn>
        {/* Nothing comes after the current period. */}
        {next !== null && (
          <Anchor component={Link} to={periodPath(scale, null)}>
            {text.current[scale]}
          </Anchor>
        )}
      </Group>
      <SegmentedControl
        aria-label={text.scale}
        data={SCALES.map((each) => ({ value: each, label: text.scales[each] }))}
        // The one asked for, while the figures are still of the other.
        value={view.scale}
        onChange={chooseScale}
      />
    </Group>
  );
}

interface TurnProps {
  label: string;
  /** Null where the pages end. */
  to: string | null;
  children: ReactNode;
}

/** Turns the page. At the end it stays a link in place, so that it keeps the focus. */
function Turn({ label, to, children }: TurnProps) {
  return (
    <ActionIcon
      component={Link}
      to={to ?? ""}
      variant="default"
      aria-label={label}
      {...(to === null && {
        "data-disabled": true,
        "aria-disabled": true,
        onClick: (event: React.MouseEvent) => event.preventDefault(),
      })}
    >
      {children}
    </ActionIcon>
  );
}
