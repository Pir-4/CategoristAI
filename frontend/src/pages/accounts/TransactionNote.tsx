import { Anchor, Button, Group, Stack, Text, Textarea } from "@mantine/core";
import { type FormEvent, type KeyboardEvent, useRef, useState } from "react";
import { fieldErrors, type Schemas } from "../../api";
import { ErrorText, useMessages } from "../../i18n";
import { useSaveNote } from "./queries";

type Transaction = Schemas["TransactionResponse"];

/** The User's own words on a Transaction: read in its row, written and cleared there. */
export function TransactionNote({ transaction }: { transaction: Transaction }) {
  const { transactionNote: text } = useMessages();
  const [field, setField] = useState<"unopened" | "open" | "closed">("unopened");

  if (field === "open") {
    return <NoteField transaction={transaction} onClose={() => setField("closed")} />;
  }
  return (
    <Text size="sm">
      {transaction.note !== null && <>{transaction.note} </>}
      <Anchor
        component="button"
        type="button"
        size="xs"
        c="dimmed"
        // The field took the focus with it: the User goes on from the same row.
        autoFocus={field === "closed"}
        onClick={() => setField("open")}
      >
        {transaction.note === null ? text.add : text.edit}
      </Anchor>
    </Text>
  );
}

interface NoteFieldProps {
  transaction: Transaction;
  onClose: () => void;
}

/** Open until the Note is saved or given up: a refusal leaves the words in it. */
function NoteField({ transaction, onClose }: NoteFieldProps) {
  const { transactionNote: text, cancel } = useMessages();
  const [note, setNote] = useState(transaction.note ?? "");
  const field = useRef<HTMLTextAreaElement>(null);
  const save = useSaveNote();

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(
      { id: transaction.id, note: note.trim() === "" ? null : note },
      {
        onSuccess: onClose,
        // The button was disabled meanwhile, which takes the focus off it.
        onError: () => field.current?.focus(),
      },
    );
  }

  function closeOnEscape(event: KeyboardEvent) {
    if (event.key === "Escape") {
      onClose();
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
    <form noValidate onSubmit={submit} onKeyDown={closeOnEscape}>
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
          <Button size="compact-sm" variant="default" onClick={onClose}>
            {cancel}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
