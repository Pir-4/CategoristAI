import { Box, Group, Table, useMantineTheme } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { type ReactNode, useRef } from "react";
import type { Schemas } from "../../api";
import { useFormat, useMessages } from "../../i18n";
import { Paged } from "../Paged";
import { SplitDrawer } from "../reimbursements/SplitDrawer";
import { TransactionSplit } from "../reimbursements/TransactionSplit";
import { PAGE_SIZE, WIDE, whole } from "../tables";
import { AmountCell, Description } from "../transactionCells";
import { usePanel } from "../usePanel";
import { canBeFiled, canBeSplit, canBeSpread } from "./filing";
import { TransactionCategory } from "./TransactionCategory";
import { TransactionNote } from "./TransactionNote";
import { TransactionSpread } from "./TransactionSpread";
import { usePickers } from "./usePickers";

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
  const { transactionTable: text } = useMessages();
  const { breakpoints } = useMantineTheme();
  // One picker in a row, wherever it stands: hidden twins would double them.
  const wide = useMediaQuery(`(min-width: ${breakpoints[WIDE]})`, undefined, {
    getInitialValueInEffect: false,
  });
  const pickers = usePickers();

  const split = usePanel<Transaction | null>(null);
  const splitButton = useRef<HTMLElement>(null);
  // As its row now stands: the panel changes it.
  const splitting = rows.find((each) => each.id === split.about?.id) ?? split.about;
  const idsOf = (among: Transaction[]) => among.map((each) => each.id);

  return (
    <>
      <Paged items={rows} size={PAGE_SIZE} onKeyboardTurn={() => pickers.focusFirst(idsOf(rows))}>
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
                    ref={pickers.refOf(row.id)}
                    onChosen={() =>
                      pickers.moveOn(row.id, idsOf(visible.slice(index + 1)), focusNextPage)
                    }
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
      <SplitDrawer
        opened={split.opened}
        panelKey={split.key}
        transfer={splitting}
        currency={currency}
        onClose={split.close}
        openedWith={splitButton}
      />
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
