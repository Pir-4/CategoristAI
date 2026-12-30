import { Alert, Badge, Button, Group, Paper, Pill, Stack, Text, Title } from "@mantine/core";
import { type FormEvent, useRef, useState } from "react";
import { ErrorText, useMessages } from "../../i18n";
import { placeError } from "../formErrors";
import { AliasesInput, FilingStartInput, NameInput } from "./accountFields";
import { type Account, useAccounts, useInstitutions, useUpdateAccount } from "./queries";
import { useAliasChange } from "./useAliasChange";

/** A setting read as it is until it is opened to be changed. */
function useEditing() {
  const [open, setOpen] = useState(false);
  const [wasOpen, setWasOpen] = useState(false);
  return {
    open,
    start: () => setOpen(true),
    stop: () => {
      setWasOpen(true);
      setOpen(false);
    },
    /** For the button that opens it: the field took the focus with it. */
    takesFocus: wasOpen,
  };
}

/** The Account's name as the heading of its page, changed where it stands. */
export function AccountName({ account }: { account: Account }) {
  const { accounts: labels, accountPage: text } = useMessages();
  const editing = useEditing();
  if (editing.open) {
    return <NameForm account={account} onClose={editing.stop} />;
  }
  return (
    <Group gap="sm">
      <Title order={2}>{account.name}</Title>
      {!account.is_active && (
        <Badge color="gray" variant="light" miw="max-content">
          {labels.closed}
        </Badge>
      )}
      <Button
        size="compact-sm"
        variant="subtle"
        autoFocus={editing.takesFocus}
        onClick={editing.start}
      >
        {text.rename}
      </Button>
    </Group>
  );
}

function NameForm({ account, onClose }: { account: Account; onClose: () => void }) {
  const { accountForm: text } = useMessages();
  const accounts = useAccounts();
  const [name, setName] = useState(account.name);
  const [missing, setMissing] = useState(false);
  const update = useUpdateAccount();
  const refusal = update.error && placeError(update.error, ["name"]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (update.isPending) {
      return;
    }
    if (name.trim() === "") {
      setMissing(true);
      return;
    }
    if (name === account.name) {
      onClose();
      return;
    }
    update.mutate({ id: account.id, name }, { onSuccess: onClose });
  }

  return (
    <form noValidate onSubmit={submit}>
      <Stack gap="xs" maw={420}>
        <NameInput
          account={account}
          accounts={accounts.data ?? []}
          value={name}
          onChange={(event) => {
            setName(event.currentTarget.value);
            setMissing(false);
            update.reset();
          }}
          error={
            missing
              ? text.nameMissing
              : (refusal?.byField.name ?? (refusal?.alert && <ErrorText of={refusal.alert} />))
          }
          autoFocus
        />
        <SaveButtons saving={update.isPending} onCancel={onClose} />
      </Stack>
    </form>
  );
}

/**
 * What else can be changed about an Account without leaving its page. Each setting
 * is saved by itself, so the one says nothing about the other.
 */
export function AccountSettings({ account }: { account: Account }) {
  return (
    <Paper withBorder p="md" w={{ base: "100%", md: 420 }}>
      <Stack>
        <FilingStart account={account} />
        <Aliases account={account} />
      </Stack>
    </Paper>
  );
}

function FilingStart({ account }: { account: Account }) {
  const { accountForm: text } = useMessages();
  const field = useRef<HTMLInputElement>(null);
  const saved = account.filing_start ?? "";
  // Null while the User changes nothing: then it follows what is saved, also
  // when that was changed elsewhere.
  const [typed, setTyped] = useState<string | null>(null);
  const [incomplete, setIncomplete] = useState(false);
  const update = useUpdateAccount();
  const value = typed ?? saved;
  const refusal = update.error && placeError(update.error, ["filing_start"]);

  function change(next: string | null) {
    setTyped(next);
    setIncomplete(false);
    update.reset();
  }

  /** Half a date reads as an empty field: saved, it would take the day away. */
  function isHalf() {
    const half = field.current?.validity.badInput ?? false;
    setIncomplete(half);
    return half;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (isHalf() || value === saved || update.isPending) {
      return;
    }
    update.mutate(
      // Null, and not left out, is what takes the day away.
      { id: account.id, filing_start: value || null },
      {
        onSuccess: () => {
          setTyped(null);
          // The buttons go, and one of them had the focus.
          field.current?.focus();
        },
      },
    );
  }

  return (
    <form noValidate onSubmit={submit}>
      <Stack gap="xs">
        <FilingStartInput
          field={field}
          value={value}
          onChange={(event) => change(event.currentTarget.value)}
          onClear={() => change("")}
          onBlur={isHalf}
          error={
            incomplete
              ? text.filingStartIncomplete
              : (refusal?.byField.filing_start ??
                (refusal?.alert && <ErrorText of={refusal.alert} />))
          }
        />
        {value !== saved && (
          <SaveButtons
            saving={update.isPending}
            onCancel={() => {
              if (field.current) {
                // Half a date is the browser's own: the value alone leaves it there.
                field.current.value = saved;
                field.current.focus();
              }
              change(null);
            }}
          />
        )}
      </Stack>
    </form>
  );
}

/** Read as they are, and opened to be changed: the help and the names to add take room. */
function Aliases({ account }: { account: Account }) {
  const { accountForm: text, accountPage: labels } = useMessages();
  const editing = useEditing();
  if (editing.open) {
    return <AliasesForm account={account} onClose={editing.stop} />;
  }
  return (
    <Stack gap={4}>
      <Group justify="space-between">
        <Text size="sm" fw={500}>
          {text.aliases}
        </Text>
        <Button
          size="compact-sm"
          variant="subtle"
          aria-label={labels.editAliases}
          autoFocus={editing.takesFocus}
          onClick={editing.start}
        >
          {labels.edit}
        </Button>
      </Group>
      {account.aliases.length === 0 ? (
        <Text size="sm" c="dimmed">
          {labels.noAliases}
        </Text>
      ) : (
        <Pill.Group>
          {account.aliases.map((alias) => (
            <Pill key={alias}>{alias}</Pill>
          ))}
        </Pill.Group>
      )}
    </Stack>
  );
}

function AliasesForm({ account, onClose }: { account: Account; onClose: () => void }) {
  const { accountForm: text } = useMessages();
  const institutions = useInstitutions();
  const [aliases, setAliases] = useState(account.aliases);
  const update = useUpdateAccount();
  const change = useAliasChange(account, aliases);
  const refusal = update.error && placeError(update.error, ["aliases"]);

  function submit(event: FormEvent) {
    event.preventDefault();
    // A click on Save takes in a name still being typed: what it does has to be
    // shown first.
    if (change.unseen || update.isPending) {
      return;
    }
    if (!change.changed) {
      onClose();
      return;
    }
    const agreement = change.agree();
    if (agreement === null) {
      return;
    }
    update.mutate(
      { id: account.id, aliases, ...agreement },
      { onSuccess: onClose, onError: change.refused },
    );
  }

  return (
    <form noValidate onSubmit={submit}>
      <Stack gap="xs">
        {refusal?.alert && (
          <Alert color="red" title={text.saveFailed}>
            <ErrorText of={refusal.alert} />
          </Alert>
        )}
        <AliasesInput
          account={account}
          accountName={account.name}
          bank={institutions.data?.find((each) => each.institution === account.institution)}
          product={account.product}
          currency={account.currency}
          aliases={aliases}
          onAliases={(next) => {
            setAliases(next);
            update.reset();
          }}
          change={change}
          error={refusal?.byField.aliases}
          autoFocus
        />
        <SaveButtons saving={change.unseen || update.isPending} onCancel={onClose} />
      </Stack>
    </form>
  );
}

interface SaveButtonsProps {
  saving: boolean;
  onCancel: () => void;
}

function SaveButtons({ saving, onCancel }: SaveButtonsProps) {
  const { accountForm: text, cancel } = useMessages();
  return (
    <Group gap="xs">
      <Button type="submit" size="compact-sm" loading={saving}>
        {text.save}
      </Button>
      <Button size="compact-sm" variant="default" onClick={onCancel}>
        {cancel}
      </Button>
    </Group>
  );
}
