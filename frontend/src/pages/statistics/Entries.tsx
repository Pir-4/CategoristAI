import {
  Anchor,
  Box,
  Center,
  Drawer,
  Loader,
  Stack,
  Table,
  Text,
  useMantineTheme,
} from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { type ReactNode, useRef } from "react";
import type { Schemas } from "../../api";
import { useFormat, useMessages } from "../../i18n";
import { canBeFiled } from "../accounts/filing";
import { type StatisticsEntry, useAccounts } from "../accounts/queries";
import { TransactionCategory } from "../accounts/TransactionCategory";
import { usePickers } from "../accounts/usePickers";
import { useCategories } from "../categories/queries";
import { LoadFailed } from "../LoadFailed";
import { Paged } from "../Paged";
import { SplitDrawer } from "../reimbursements/SplitDrawer";
import { PAGE_SIZE, WIDE, whole } from "../tables";
import { Description } from "../transactionCells";
import { usePanel } from "../usePanel";
import { type Cell, figureOf } from "./cells";
import { type Statistics, useEntries } from "./queries";

type Transaction = Schemas["TransactionResponse"];

interface EntriesProps {
  /** The figure it is about, kept by `usePanel`; null until the first one. */
  panel: { opened: boolean; key: number; about: Cell | null; close: () => void };
  /** The page as it now stands. */
  statistics: Statistics;
}

/** What a figure is made of, in a panel beside the page. */
export function Entries({ panel, statistics }: EntriesProps) {
  const split = usePanel<Transaction | null>(null);
  const splitButton = useRef<HTMLElement>(null);
  const { about: cell } = panel;
  return (
    <Drawer.Stack>
      <Drawer
        stackId="entries"
        opened={panel.opened}
        onClose={panel.close}
        position="right"
        size="lg"
        title={cell?.name}
        // By hand: Mantine would look for it again when the split over this one
        // closes, and find the button in here.
        returnFocus={false}
        onExitTransitionEnd={() => cell?.openedWith.focus()}
        // Light enough to see the figures follow beside the panel.
        overlayProps={{ backgroundOpacity: 0.15 }}
      >
        {cell && (
          <EntryList
            key={panel.key}
            cell={cell}
            figure={figureOf(statistics, cell)}
            onSplit={(transfer, button) => {
              splitButton.current = button;
              split.open(transfer);
            }}
          />
        )}
      </Drawer>
      {cell && (
        <SplitDrawer
          stackId="split"
          opened={split.opened}
          panelKey={split.key}
          transfer={split.about}
          currency={cell.shown.currency}
          onClose={split.close}
          openedWith={splitButton}
        />
      )}
    </Drawer.Stack>
  );
}

interface EntryListProps {
  cell: Cell;
  /** As it now stands: a Category changed here moves it. */
  figure: string | null;
  onSplit: (transfer: Transaction, button: HTMLElement) => void;
}

function EntryList({ cell, figure, onSplit }: EntryListProps) {
  const { statistics: text } = useMessages();
  const format = useFormat();
  const entries = useEntries(cell);
  const pickers = usePickers();
  const { breakpoints } = useMantineTheme();
  const wide = useMediaQuery(`(min-width: ${breakpoints[WIDE]})`);
  const { currency } = cell.shown;

  // Only a whole Transaction is filed here: a purchase is in its split.
  const idsOf = (among: StatisticsEntry[]) =>
    among.filter((each) => each.kind === "transaction").map((each) => each.transaction.id);

  return (
    // A name can be one long word: it breaks rather than widen the panel.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Text aria-live="polite">
        {[cell.period, figure !== null && format.money(figure, currency)]
          .filter(Boolean)
          .join(": ")}
      </Text>
      {entries.error && (
        <LoadFailed
          title={text.entriesFailed}
          error={entries.error}
          retrying={entries.isFetching}
          onRetry={() => entries.refetch()}
        />
      )}
      {entries.isPending && (
        <Center py="xl">
          <Loader />
        </Center>
      )}
      {entries.data?.length === 0 && <Text>{text.noEntries}</Text>}
      {entries.data && entries.data.length > 0 && (
        <Paged
          items={entries.data}
          size={PAGE_SIZE}
          onKeyboardTurn={() => pickers.focusFirst(idsOf(entries.data))}
        >
          {(visible, focusNextPage) => (
            <Table aria-label={`${cell.name}, ${cell.period}`}>
              <Table.Tbody>
                {visible.map((entry, index) => (
                  <EntryRow
                    key={entry.purchase?.id ?? entry.transaction.id}
                    entry={entry}
                    currency={currency}
                    onSplit={(button) => onSplit(entry.transaction, button)}
                  >
                    {entry.kind === "transaction" && canBeFiled(entry.transaction) && (
                      <TransactionCategory
                        transaction={entry.transaction}
                        // What is in a figure is never from before it.
                        filingStart={null}
                        // Below 16px an iPhone zooms the page into the field.
                        size={wide ? "xs" : "md"}
                        ref={pickers.refOf(entry.transaction.id)}
                        onChosen={() =>
                          pickers.moveOn(
                            entry.transaction.id,
                            idsOf(visible.slice(index + 1)),
                            focusNextPage,
                          )
                        }
                      />
                    )}
                  </EntryRow>
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Paged>
      )}
    </Stack>
  );
}

interface EntryRowProps {
  entry: StatisticsEntry;
  currency: Schemas["Currency"];
  /** Called with the button, for the focus to come back to. */
  onSplit: (button: HTMLElement) => void;
  /** The picker of one that is filed here. */
  children: ReactNode;
}

function EntryRow({ entry, currency, onSplit, children }: EntryRowProps) {
  const { statistics: text, split } = useMessages();
  const format = useFormat();
  const accounts = useAccounts();
  const categories = useCategories();
  const { transaction, purchase } = entry;
  const account = accounts.data?.find((each) => each.id === transaction.account_id)?.name;
  const amount = format.money(entry.amount, currency);
  const isWhole = entry.kind === "transaction";
  const details = [
    isWhole ? format.moment(transaction.start_date) : format.day(entry.day),
    account,
    purchase && categories.data?.find((each) => each.id === purchase.category_id)?.name,
  ];

  return (
    <Table.Tr>
      <Table.Td>
        {purchase ? (
          <Text size="sm">
            {[purchase.merchant, purchase.description].filter(Boolean).join(" · ") || text.purchase}
          </Text>
        ) : (
          <Description row={transaction} folded={[]} />
        )}
        <Text size="xs" c="dimmed">
          {details.filter(Boolean).join(" · ")}
        </Text>
        {isWhole && transaction.note !== null && <Text size="sm">{transaction.note}</Text>}
        {children && <Box mt={4}>{children}</Box>}
        {!isWhole && (
          <Text size="sm">
            {purchase ? text.paidBack(transaction.merchant) : split.left(amount)}{" "}
            <Anchor
              component="button"
              type="button"
              size="xs"
              c="dimmed"
              aria-label={split.purchasesOf(transaction.merchant)}
              onClick={(event) => onSplit(event.currentTarget)}
            >
              {split.purchases}
            </Anchor>
          </Text>
        )}
      </Table.Td>
      <Table.Td ta="right" style={{ ...whole, verticalAlign: "top" }}>
        {amount}
        {isWhole && Number(transaction.fee) !== 0 && (
          <Text size="xs" c="dimmed">
            {text.withFee(format.money(transaction.fee, currency))}
          </Text>
        )}
      </Table.Td>
    </Table.Tr>
  );
}
