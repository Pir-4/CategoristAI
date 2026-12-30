import { Badge, Box, Drawer, Group, Table, Text, useMantineTheme } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { type ReactNode, useRef } from "react";
import type { Schemas } from "../api";
import { useFormat, useMessages } from "../i18n";
import { canBeFiled, canBeSplit, TransactionCategory } from "./accounts/TransactionCategory";
import { TransactionNote } from "./accounts/TransactionNote";
import { Paged } from "./Paged";
import { SplitPanel } from "./reimbursements/SplitPanel";
import { TransactionSplit } from "./reimbursements/TransactionSplit";
import { WIDE, whole } from "./tables";
import { usePanel } from "./usePanel";

const PAGE_SIZE = 25;

type Transaction = Schemas["TransactionResponse"];
type BatchRow = Schemas["BatchTransactionResponse"];

/**
 * The rows of one statement are read against it: each says where in its file it
 * is, and the day the bank booked it. An Account's history shows when each
 * payment was made, its Purchase Day, and the User's Category and Note for it;
 * `filingStart` is the Account's own.
 */
type TransactionTableProps = { currency: Schemas["Currency"] } & (
  | { rows: BatchRow[]; statement: true; filingStart?: undefined }
  | { rows: Transaction[]; statement?: false; filingStart: string | null }
);

/** Transactions of one Account, in the order given, a page at a time. */
export function TransactionTable({
  rows,
  currency,
  statement = false,
  filingStart = null,
}: TransactionTableProps) {
  const { transactionTable: text, split: splitText } = useMessages();
  const { breakpoints } = useMantineTheme();
  // One picker in a row, wherever it stands: hidden twins would double them.
  const wide = useMediaQuery(`(min-width: ${breakpoints[WIDE]})`, undefined, {
    getInitialValueInEffect: false,
  });
  const touch = useMediaQuery("(pointer: coarse)");
  // The pickers drawn now, by the Transaction. Not every row has one.
  const pickers = useRef(new Map<string, HTMLInputElement>());

  const split = usePanel<Transaction | null>(null);
  const splitButton = useRef<HTMLElement>(null);
  // As its row now stands: the panel changes it.
  const splitting = rows.find((each) => each.id === split.about?.id) ?? split.about;

  function focusFirst(among: (Transaction | BatchRow)[]) {
    const row = among.find((each) => pickers.current.has(each.id));
    if (row === undefined) {
      return false;
    }
    pickers.current.get(row.id)?.focus();
    return true;
  }

  return (
    <>
      <Paged<Transaction | BatchRow>
        items={rows}
        size={PAGE_SIZE}
        onKeyboardTurn={() => focusFirst(rows)}
      >
        {(visible, focusNextPage) => (
          <Table>
            <Table.Thead style={whole}>
              <Table.Tr>
                {statement && <Table.Th visibleFrom={WIDE}>{text.row}</Table.Th>}
                <Table.Th visibleFrom={WIDE}>{text.date}</Table.Th>
                <Table.Th>{text.description}</Table.Th>
                <Table.Th visibleFrom={WIDE}>{text.type}</Table.Th>
                {!statement && wide && <Table.Th w={220}>{text.category}</Table.Th>}
                <Table.Th ta="right">{text.amount}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {visible.map((row, index) => {
                const picker = !statement && canBeFiled(row) && (
                  <TransactionCategory
                    transaction={row}
                    filingStart={filingStart}
                    // Below 16px an iPhone zooms the page into the field.
                    size={wide ? "xs" : "md"}
                    ref={(input) => {
                      if (input) {
                        pickers.current.set(row.id, input);
                      }
                      return () => {
                        pickers.current.delete(row.id);
                      };
                    }}
                    onChosen={() => {
                      const field = pickers.current.get(row.id);
                      if (field === undefined || field !== document.activeElement) {
                        // A new Category took its time, and the User went on.
                        return;
                      }
                      if (touch) {
                        // The next field would bring up the keyboard, over the list.
                        field.blur();
                      } else if (!focusFirst(visible.slice(index + 1))) {
                        focusNextPage();
                      }
                    }}
                  />
                );
                const category =
                  !statement && canBeSplit(row) ? (
                    <TransactionSplit
                      transaction={row}
                      currency={currency}
                      filingStart={filingStart}
                      onOpen={(button) => {
                        splitButton.current = button;
                        split.open(row);
                      }}
                    >
                      {picker}
                    </TransactionSplit>
                  ) : (
                    picker
                  );
                return (
                  <Row
                    key={row.id}
                    row={row}
                    currency={currency}
                    statement={statement}
                    category={category}
                    wide={wide}
                  />
                );
              })}
            </Table.Tbody>
          </Table>
        )}
      </Paged>
      <Drawer
        opened={split.opened}
        onClose={split.close}
        position="right"
        title={splitText.title}
        // By hand: a field of the panel has the focus before Mantine looks
        // where it was, and it would be sent back into the closed panel.
        returnFocus={false}
        onExitTransitionEnd={() => splitButton.current?.focus()}
        // Light enough to keep reading the list beside the panel.
        overlayProps={{ backgroundOpacity: 0.15 }}
      >
        {splitting && (
          <SplitPanel
            key={split.key}
            transfer={splitting}
            currency={currency}
            onDone={split.close}
          />
        )}
      </Drawer>
    </>
  );
}

interface RowProps {
  row: Transaction | BatchRow;
  currency: Schemas["Currency"];
  statement: boolean;
  /** The picker or the split of a transfer, or false where there is nothing to choose. */
  category: ReactNode;
  wide: boolean;
}

function Row({ row, currency, statement, category, wide }: RowProps) {
  const { transactionTable: text, transactionTypes, bankStates } = useMessages();
  const format = useFormat();
  const date = statement ? format.day(row.completed_date) : format.moment(row.start_date);
  const type = transactionTypes[row.transaction_type];
  const position = "row_number" in row ? row.row_number : null;
  return (
    <Table.Tr>
      {statement && (
        <Table.Td visibleFrom={WIDE} style={whole}>
          {position}
        </Table.Td>
      )}
      <Table.Td visibleFrom={WIDE} style={whole}>
        {date}
      </Table.Td>
      <Table.Td>
        <Group gap="xs">
          <Text size="sm">{row.merchant}</Text>
          {row.bank_state !== "settled" && (
            <Badge size="sm" variant="light" color="gray" miw="max-content">
              {bankStates[row.bank_state]}
            </Badge>
          )}
          {"was_pending" in row && row.was_pending && (
            <Badge size="sm" variant="light" miw="max-content">
              {text.wasPending}
            </Badge>
          )}
        </Group>
        <Text size="xs" c="dimmed" hiddenFrom={WIDE}>
          {[position !== null && text.rowNumber(position), date, type].filter(Boolean).join(" · ")}
        </Text>
        {!statement && <TransactionNote transaction={row} />}
        {!wide && category && <Box mt={4}>{category}</Box>}
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {type}
      </Table.Td>
      {!statement && wide && <Table.Td>{category}</Table.Td>}
      <Table.Td ta="right" style={whole}>
        {format.money(row.amount, currency)}
        {Number(row.fee) !== 0 && (
          <Text size="xs" c="dimmed">
            {text.fee(format.money(row.fee, currency))}
          </Text>
        )}
      </Table.Td>
    </Table.Tr>
  );
}
