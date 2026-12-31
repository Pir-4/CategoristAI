import { Box, Drawer, Group, Table, useMantineTheme } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { type ReactNode, useRef } from "react";
import type { Schemas } from "../../api";
import { useFormat, useMessages } from "../../i18n";
import { Paged } from "../Paged";
import { SplitPanel } from "../reimbursements/SplitPanel";
import { TransactionSplit } from "../reimbursements/TransactionSplit";
import { PAGE_SIZE, WIDE, whole } from "../tables";
import { AmountCell, Description } from "../transactionCells";
import { usePanel } from "../usePanel";
import { canBeFiled, canBeSplit, canBeSpread } from "./filing";
import { TransactionCategory } from "./TransactionCategory";
import { TransactionNote } from "./TransactionNote";
import { TransactionSpread } from "./TransactionSpread";

type Transaction = Schemas["TransactionResponse"];

interface HistoryTableProps {
  rows: Transaction[];
  currency: Schemas["Currency"];
  /** The Account's own (GLOSSARY: Filing Start). */
  filingStart: string | null;
}

/**
 * Transactions of one Account in the order given, each with its Purchase Day
 * and what the User says of it: its Category or its split, its Note and the
 * months it covers.
 */
export function HistoryTable({ rows, currency, filingStart }: HistoryTableProps) {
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

  function focusFirst(among: Transaction[]) {
    const row = among.find((each) => pickers.current.has(each.id));
    if (row === undefined) {
      return false;
    }
    pickers.current.get(row.id)?.focus();
    return true;
  }

  return (
    <>
      <Paged items={rows} size={PAGE_SIZE} onKeyboardTurn={() => focusFirst(rows)}>
        {(visible, focusNextPage) => (
          <Table>
            <Table.Thead style={whole}>
              <Table.Tr>
                <Table.Th visibleFrom={WIDE}>{text.date}</Table.Th>
                <Table.Th>{text.description}</Table.Th>
                <Table.Th visibleFrom={WIDE}>{text.type}</Table.Th>
                {wide && <Table.Th w={220}>{text.category}</Table.Th>}
                <Table.Th ta="right">{text.amount}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {visible.map((row, index) => {
                const picker = canBeFiled(row) && (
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
                const category = canBeSplit(row) ? (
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
                  <HistoryRow
                    key={row.id}
                    row={row}
                    currency={currency}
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

interface HistoryRowProps {
  row: Transaction;
  currency: Schemas["Currency"];
  /** The picker or the split of a transfer, or false where there is nothing to choose. */
  category: ReactNode;
  wide: boolean;
}

function HistoryRow({ row, currency, category, wide }: HistoryRowProps) {
  const { transactionTypes } = useMessages();
  const format = useFormat();
  const date = format.moment(row.start_date);
  const type = transactionTypes[row.transaction_type];
  return (
    <Table.Tr>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {date}
      </Table.Td>
      <Table.Td>
        <Description row={row} folded={[date, type]} />
        <Group gap={0} style={{ columnGap: "var(--mantine-spacing-sm)" }}>
          <TransactionNote transaction={row} />
          {canBeSpread(row) && <TransactionSpread transaction={row} />}
        </Group>
        {!wide && category && <Box mt={4}>{category}</Box>}
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {type}
      </Table.Td>
      {wide && <Table.Td>{category}</Table.Td>}
      <AmountCell row={row} currency={currency} />
    </Table.Tr>
  );
}
