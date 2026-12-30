import { Anchor, Stack, Text } from "@mantine/core";
import type { ReactNode } from "react";
import type { Schemas } from "../../api";
import { useFormat, useMessages } from "../../i18n";
import { useReimbursements } from "./queries";

interface TransactionSplitProps {
  /** One that `canBeSplit`. */
  transaction: Schemas["TransactionResponse"];
  currency: Schemas["Currency"];
  /** Called with the button, for the focus to come back to when the panel closes. */
  onOpen: (button: HTMLElement) => void;
  /** Its Category, for one that is not split. */
  children: ReactNode;
}

/**
 * A transfer in its row: its Category and the offer to split it, or how much of
 * a split one is still to be accounted for and the way to its purchases.
 */
export function TransactionSplit({
  transaction,
  currency,
  onOpen,
  children,
}: TransactionSplitProps) {
  const { split: text } = useMessages();
  const isSplit = transaction.reimbursement_id !== null;
  return (
    <Stack gap={4} align="stretch">
      {isSplit ? <SplitState transaction={transaction} currency={currency} /> : children}
      {/* One button for both, so that the one the panel was opened with stays. */}
      <Anchor
        component="button"
        type="button"
        size="xs"
        c="dimmed"
        ta="left"
        w="fit-content"
        aria-label={(isSplit ? text.purchasesOf : text.splitOf)(transaction.merchant)}
        onClick={(event) => onOpen(event.currentTarget)}
      >
        {isSplit ? text.purchases : text.split}
      </Anchor>
    </Stack>
  );
}

function SplitState({
  transaction,
  currency,
}: Pick<TransactionSplitProps, "transaction" | "currency">) {
  const { split: text } = useMessages();
  const format = useFormat();
  const reimbursements = useReimbursements();
  if (transaction.status !== "uncategorized") {
    return <Text size="sm">{text.done}</Text>;
  }
  const found = reimbursements.data?.find((each) => each.id === transaction.reimbursement_id);
  return (
    <Text size="sm">
      {found ? text.left(format.money(found.remainder, currency)) : text.inPart}
    </Text>
  );
}
