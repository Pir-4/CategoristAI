import {
  Button,
  Center,
  EmptyState,
  Group,
  Loader,
  SegmentedControl,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { Link } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { LoadFailed } from "../LoadFailed";
import { usePanel } from "../usePanel";
import type { Cell, OpenFigure } from "./cells";
import { DataThrough } from "./DataThrough";
import { Entries } from "./Entries";
import { LeftToFile } from "./LeftToFile";
import { MonthComparison } from "./MonthComparison";
import { PeriodBar } from "./PeriodBar";
import { columnFullName, periodName } from "./periodNames";
import { useStatistics } from "./queries";
import { SpendingCharts } from "./SpendingCharts";
import { StatisticsSummary } from "./StatisticsSummary";
import { StatisticsTable } from "./StatisticsTable";
import { Switches } from "./Switches";
import { useStatisticsView } from "./view";

/** What the User earned, spent and put aside, by Category and month. */
export function StatisticsPage() {
  const { statistics: text, shell } = useMessages();
  const { view, chooseCurrency, chooseSpread, show, showEverything } = useStatisticsView();
  const statistics = useStatistics(view);
  const { data } = statistics;
  const format = useFormat();
  const opened = usePanel<Cell | null>(null);

  const openFigure: OpenFigure = (row, name, index, openedWith) => {
    const column = index === null ? undefined : data?.columns[index];
    if (!data?.currency) {
      return;
    }
    const { first, last } = column ?? data.period;
    const { hidden_category_id, hidden_account_id, spread } = view;
    opened.open({
      row,
      openedWith,
      first,
      last,
      shown: {
        currency: data.currency,
        hidden_category_id,
        hidden_account_id,
        ...(spread && { spread }),
      },
      name,
      period: column
        ? columnFullName(data.period.scale, column, format)
        : periodName(data.period, format),
    });
  };

  return (
    // A Category's name can be one long word: it breaks rather than widen the page.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Group justify="space-between">
        <Title order={2}>{text.title}</Title>
        <Group gap="sm">
          {/* A choice only once there is one to make. */}
          {data?.currency && data.currencies.length > 1 && (
            <SegmentedControl
              aria-label={text.currency}
              data={data.currencies}
              // The one asked for, while the figures are still in the other.
              value={view.currency ?? data.currency}
              onChange={chooseCurrency}
            />
          )}
          {/* Always: with nothing to show as paid, there may be something spread. */}
          <SegmentedControl
            aria-label={text.payments}
            data={[
              { value: "paid", label: text.asPaid },
              { value: "spread", label: text.spread },
            ]}
            value={view.spread ? "spread" : "paid"}
            onChange={(value) => chooseSpread(value === "spread")}
          />
        </Group>
      </Group>
      {view.spread && (
        <Text size="sm" c="dimmed">
          {text.spreadHint}
        </Text>
      )}

      {/* Over figures read before, too: they may be old. */}
      {statistics.error && (
        <LoadFailed
          title={text.loadFailed}
          error={statistics.error}
          retrying={statistics.isFetching}
          onRetry={() => statistics.refetch()}
        />
      )}
      {statistics.isPending && (
        <Center py="xl">
          <Loader />
        </Center>
      )}

      {data?.currency && data.anything_filed && (
        <Switches
          currency={data.currency}
          hidden={view}
          onShow={show}
          onShowEverything={showEverything}
        />
      )}
      {data && !data.anything_filed && (
        <EmptyState py="xl" title={text.nothing} description={text.nothingHint}>
          <EmptyState.Actions>
            <Button variant="default" component={Link} to="/accounts">
              {shell.accounts}
            </Button>
            <Button variant="default" component={Link} to="/categories">
              {shell.categories}
            </Button>
          </EmptyState.Actions>
        </EmptyState>
      )}
      {data?.anything_filed && (
        <Stack aria-busy={statistics.isPlaceholderData}>
          <PeriodBar period={data.period} />
          <DataThrough through={data.data_through} />
          <StatisticsSummary statistics={data} onOpen={openFigure} />
          <SpendingCharts statistics={data} />
          <Text size="xs" c="dimmed">
            {text.openHint}
          </Text>
          <StatisticsTable statistics={data} onOpen={openFigure} />
          <Entries panel={opened} statistics={data} />
        </Stack>
      )}
      {data?.anything_filed && view.scale === "month" && <MonthComparison view={view} />}
      {data?.currency && (
        <LeftToFile
          currency={data.currency}
          // With nothing filed there are no figures, nor switches to undo it by.
          hiddenAccounts={data.anything_filed ? view.hidden_account_id : []}
        />
      )}
    </Stack>
  );
}
