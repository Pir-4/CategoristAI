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
import { lastMonth } from "../accounts/months";
import { useAccounts } from "../accounts/queries";
import { TransactionCategory } from "../accounts/TransactionCategory";
import { usePickers } from "../accounts/usePickers";
import { useCategories } from "../categories/queries";
import { LoadFailed } from "../LoadFailed";
import { Paged } from "../Paged";
import { SplitDrawer } from "../reimbursements/SplitDrawer";
import { PAGE_SIZE, WIDE, whole } from "../tables";
import { Description } from "../transactionCells";
import { usePanel } from "../usePanel";
import { type Cell, figureOf, hasInside, isNotFiled } from "./cells";
import { type Statistics, useEntries } from "./queries";
import type { StatisticsEntry } from "./refresh";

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
  const accounts = useAccounts();
  const pickers = usePickers();
  const { breakpoints } = useMantineTheme();
  const wide = useMediaQuery(`(min-width: ${breakpoints[WIDE]})`);
  const { currency } = cell.shown;
  // Money without a Category is filed one row after another. Elsewhere one row
  // is corrected, and the picker of the next would only be in the way.
  const isFiling = isNotFiled(cell.row);

  const idsOf = (among: StatisticsEntry[]) =>
    among.filter(isTransaction).map((each) => each.transaction.id);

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
          {...(isFiling && {
            onKeyboardTurn: () => pickers.focusFirst(idsOf(entries.data)),
          })}
        >
          {(visible, focusNextPage) => (
            <Table aria-label={`${cell.name}, ${cell.period}`}>
              <Table.Tbody>
                {visible.map((entry, index) => (
                  <EntryRow
                    key={entry.purchase?.id ?? entry.transaction.id}
                    entry={entry}
                    cell={cell}
                    onSplit={(button) => onSplit(entry.transaction, button)}
                  >
                    {isTransaction(entry) && canBeFiled(entry.transaction) && (
                      <TransactionCategory
                        transaction={entry.transaction}
                        // Before it can only be a payment whose parts are not.
                        filingStart={
                          accounts.data?.find((each) => each.id === entry.transaction.account_id)
                            ?.filing_start ?? null
                        }
                        // Below 16px an iPhone zooms the page into the field.
                        size={wide ? "xs" : "md"}
                        ref={pickers.refOf(entry.transaction.id)}
                        onChosen={() =>
                          isFiling
                            ? pickers.moveOn(
                                entry.transaction.id,
                                idsOf(visible.slice(index + 1)),
                                focusNextPage,
                              )
                            : pickers.leave(entry.transaction.id)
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

/** A Transaction, whole or a part of it, which is filed here. A purchase and what is left are in their split. */
function isTransaction({ kind }: StatisticsEntry): boolean {
  return kind === "transaction" || kind === "part";
}

interface EntryRowProps {
  entry: StatisticsEntry;
  /** The figure it was listed for. */
  cell: Cell;
  /** Called with the button, for the focus to come back to. */
  onSplit: (button: HTMLElement) => void;
  /** The picker of one that is filed here. */
  children: ReactNode;
}

function EntryRow({ entry, cell, onSplit, children }: EntryRowProps) {
  const { statistics: text, split } = useMessages();
  const format = useFormat();
  const accounts = useAccounts();
  const categories = useCategories();
  const { transaction, purchase } = entry;
  const { currency } = cell.shown;
  const account = accounts.data?.find((each) => each.id === transaction.account_id)?.name;
  const amount = format.money(entry.amount, currency);
  const { spread } = transaction;
  const isSplit = !isTransaction(entry);
  const filed = purchase ?? (!isSplit && canBeFiled(transaction) ? transaction : null);
  // Undefined until the Categories are there, one made in the picker included.
  const category = filed?.category_id
    ? categories.data?.find((each) => each.id === filed.category_id)
    : null;
  const isGone = filed !== null && category !== undefined && !hasInside(cell, category);
  const details = [
    // Of a part, when all of it was paid.
    !isSplit ? format.moment(transaction.start_date) : format.day(entry.day),
    account,
    purchase && category?.name,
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
        {entry.whole !== null && (
          <Text size="sm">
            {text.partOf(
              format.money(entry.whole, currency),
              // Gone with a Category that was taken away here.
              spread && format.months(spread.first_month, lastMonth(spread)),
            )}
          </Text>
        )}
        {!isSplit && transaction.note !== null && <Text size="sm">{transaction.note}</Text>}
        {children && <Box mt={4}>{children}</Box>}
        {isGone && (
          <Text size="xs" c="dimmed">
            {text.notHereAnyMore}
          </Text>
        )}
        {isSplit && (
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
        {entry.kind === "transaction" && Number(transaction.fee) !== 0 && (
          <Text size="xs" c="dimmed">
            {text.withFee(format.money(transaction.fee, currency))}
          </Text>
        )}
      </Table.Td>
    </Table.Tr>
  );
}
