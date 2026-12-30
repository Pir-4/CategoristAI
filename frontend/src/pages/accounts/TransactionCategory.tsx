import { notifications } from "@mantine/notifications";
import type { Ref } from "react";
import type { Schemas } from "../../api";
import { ErrorText, Message, useMessages } from "../../i18n";
import { CategoryPicker } from "../categories/CategoryPicker";
import { asksForCategory } from "./filing";
import { useUpdateTransaction } from "./queries";

type Transaction = Schemas["TransactionResponse"];

interface TransactionCategoryProps {
  transaction: Transaction;
  /** The day its Account is filed from (GLOSSARY: Filing Start), if it has one. */
  filingStart: string | null;
  size: "xs" | "md";
  ref: Ref<HTMLInputElement>;
  /** A Category was chosen, and the User is done with this row. */
  onChosen: () => void;
}

/** The Category of a Transaction in its row: a choice is saved at once. */
export function TransactionCategory({
  transaction,
  filingStart,
  size,
  ref,
  onChosen,
}: TransactionCategoryProps) {
  const { transactionCategory: text } = useMessages();
  const update = useUpdateTransaction(transaction.id);
  // Until it is answered the choice is shown, not stored: a refused one is
  // gone by itself, and what is stored shows again.
  const shown = update.isPending ? (update.variables.category_id ?? null) : transaction.category_id;

  function save(category_id: string | null) {
    // The promise and not `onError`: that is called for the last choice only,
    // and not at all once the User has turned the page.
    update.mutateAsync({ category_id }).catch((error: Error) =>
      notifications.show({
        color: "red",
        title: <Message of={(m) => m.transactionCategory.notSaved(transaction.merchant)} />,
        message: <ErrorText of={error} />,
        // The User is rows further by now: it stays until it is read.
        autoClose: false,
      }),
    );
  }

  return (
    <CategoryPicker
      ref={ref}
      size={size}
      label={text.of(transaction.merchant)}
      {...(!asksForCategory(transaction, filingStart) && { placeholder: text.notAsked })}
      value={shown}
      onChange={(id) => {
        if (id !== shown) {
          save(id);
        }
        if (id !== null) {
          onChosen();
        }
      }}
    />
  );
}
