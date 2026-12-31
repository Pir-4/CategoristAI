import { Anchor, Button, Group, Stack, Text, Textarea } from "@mantine/core";
import { type FormEvent, type KeyboardEvent, useRef, useState } from "react";
import { fieldErrors, type Schemas } from "../../api";
import { ErrorText, useMessages } from "../../i18n";
import { useUpdateTransaction } from "./queries";
import { hasFocus, useRowForm } from "./rowForm";

type Transaction = Schemas["TransactionResponse"];

/** The User's own words on a Transaction: read in its row, written and cleared there. */
export function TransactionNote({ transaction }: { transaction: Transaction }) {
  const { transactionNote: text } = useMessages();
  const form = useRowForm();

  if (form.isOpen) {
    return <NoteField transaction={transaction} onClose={form.close} />;
  }
  return (
    <Text size="sm">
      {transaction.note !== null && <>{transaction.note} </>}
      <Anchor
        component="button"
        type="button"
        size="xs"
        c="dimmed"
        autoFocus={form.takesFocus}
        onClick={form.open}
      >
        {transaction.note === null ? text.add : text.edit}
      </Anchor>
    </Text>
  );
}

interface NoteFieldProps {
  transaction: Transaction;
  /** `hadFocus` is false when the User is elsewhere on the page by now. */
  onClose: (hadFocus: boolean) => void;
}

/** Open until the Note is saved or given up: a refusal leaves the words in it. */
function NoteField({ transaction, onClose }: NoteFieldProps) {
  const { transactionNote: text, cancel } = useMessages();
  const [note, setNote] = useState(transaction.note ?? "");
  const field = useRef<HTMLTextAreaElement>(null);
  const save = useUpdateTransaction(transaction.id);

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(
      { note: note.trim() === "" ? null : note },
      {
        onSuccess: () => onClose(hasFocus(field.current?.form)),
        onError: () => {
          if (hasFocus(field.current?.form)) {
            field.current?.focus();
          }
        },
      },
    );
  }

  function closeOnEscape(event: KeyboardEvent) {
    if (event.key === "Escape") {
      onClose(true);
    }
  }

  function saveOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Not the Enter that picks a word in an input method.
    if (event.key === "Enter" && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <form noValidate onSubmit={submit} onKeyDown={closeOnEscape} style={{ width: "100%" }}>
      <Stack gap="xs" my={4}>
        <Textarea
          ref={field}
          aria-label={text.label}
          autosize
          autoFocus
          // A browser puts the cursor before the text.
          onFocus={(event) => event.currentTarget.setSelectionRange(note.length, note.length)}
          maw={480}
          value={note}
          onChange={(event) => setNote(event.currentTarget.value)}
          onKeyDown={saveOnEnter}
          error={save.error && <ErrorText of={fieldErrors(save.error).note ?? save.error} />}
        />
        <Group gap="xs">
          <Button type="submit" size="compact-sm" loading={save.isPending}>
            {text.save}
          </Button>
          <Button size="compact-sm" variant="default" onClick={() => onClose(true)}>
            {cancel}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
