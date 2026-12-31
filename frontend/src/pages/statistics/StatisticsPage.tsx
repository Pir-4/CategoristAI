import {
  Button,
  Center,
  EmptyState,
  Group,
  Loader,
  SegmentedControl,
  Stack,
  Title,
} from "@mantine/core";
import { Link } from "react-router";
import { useMessages } from "../../i18n";
import { LoadFailed } from "../LoadFailed";
import { DataThrough } from "./DataThrough";
import { LeftToFile } from "./LeftToFile";
import { MonthComparison } from "./MonthComparison";
import { PeriodBar } from "./PeriodBar";
import { useStatistics } from "./queries";
import { SpendingCharts } from "./SpendingCharts";
import { StatisticsSummary } from "./StatisticsSummary";
import { StatisticsTable } from "./StatisticsTable";
import { Switches } from "./Switches";
import { useStatisticsView } from "./view";

/** What the User earned, spent and put aside, by Category and month. */
export function StatisticsPage() {
  const { statistics: text, shell } = useMessages();
  const { view, chooseCurrency, show, showEverything } = useStatisticsView();
  const statistics = useStatistics(view);
  const { data } = statistics;

  return (
    // A Category's name can be one long word: it breaks rather than widen the page.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Group justify="space-between">
        <Title order={2}>{text.title}</Title>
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
      </Group>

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
          <StatisticsSummary statistics={data} />
          <SpendingCharts statistics={data} />
          <StatisticsTable statistics={data} />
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
