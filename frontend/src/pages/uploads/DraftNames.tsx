import { Alert, Anchor, Button, Group, Paper, Select, Stack, Text, Title } from "@mantine/core";
import { useState } from "react";
import { Link } from "react-router";
import { ErrorText, useFormat, useMessages } from "../../i18n";
import { AliasEffect } from "../accounts/AliasEffect";
import { OutsideButton } from "../accounts/OutsideButton";
import {
  type Account,
  type TransferName,
  useAddAlias,
  useTransferNames,
} from "../accounts/queries";
import { TransferNames } from "../accounts/TransferNames";
import { useAliasChange } from "../accounts/useAliasChange";
import { LoadFailed } from "../LoadFailed";
import type { Batch } from "./queries";

interface DraftNamesProps {
  batch: Batch;
  accounts: Account[];
}

/**
 * The names this Draft's external transfers carry, each to be given to one of
 * the User's other Accounts as an Alias. Nothing here has to be done before
 * confirming: most of the names are other people.
 */
export function DraftNames({ batch, accounts }: DraftNamesProps) {
  const { transferNames: text } = useMessages();
  const names = useTransferNames(batch.batch_id);
  // One at a time: each Alias saved changes what the next one would do.
  const [picked, setPicked] = useState<{ name: string; accountId: string } | null>(null);

  if (names.data === undefined) {
    return (
      names.error && (
        <LoadFailed
          title={text.loadFailed}
          error={names.error}
          retrying={names.isFetching}
          onRetry={() => names.refetch()}
        />
      )
    );
  }
  if (names.data.length === 0) {
    return null;
  }

  // An Account's own statement never names it as the other end.
  const others = accounts.filter((each) => each.id !== batch.account_id);
  return (
    <Stack gap="sm">
      <Title order={3}>{text.title}</Title>
      {names.data.some((each) => !each.is_outside) && <Text>{text.why}</Text>}
      {others.length === 0 && (
        <Alert color="blue" title={text.noOther}>
          {text.noOtherWhy}{" "}
          <Anchor component={Link} to="/accounts" inherit>
            {text.toAccounts}
          </Anchor>
        </Alert>
      )}
      <TransferNames names={names.data}>
        {(each) => {
          const accountId = picked?.name === each.name ? picked.accountId : null;
          const account = others.find(({ id }) => id === accountId);
          return (
            <Stack gap="xs">
              <NameRow
                name={each}
                accounts={others}
                accountId={account?.id ?? null}
                onPick={(id) => setPicked(id === null ? null : { name: each.name, accountId: id })}
              />
              {account && (
                <GiveName
                  // Another Account is another question, its refusal included.
                  key={account.id}
                  name={each.name}
                  account={account}
                  onDone={() => setPicked(null)}
                />
              )}
            </Stack>
          );
        }}
      </TransferNames>
    </Stack>
  );
}

interface NameRowProps {
  name: TransferName;
  accounts: Account[];
  accountId: string | null;
  onPick: (accountId: string | null) => void;
}

function NameRow({ name: each, accounts, accountId, onPick }: NameRowProps) {
  const { transferNames: text } = useMessages();
  const format = useFormat();
  const { name, transfers, can_be_alias } = each;
  // Two Accounts may share a name, so what each is stands beside it. The
  // closed ones come last: old statements still name them.
  const choices = [
    ...accounts.filter((each) => each.is_active),
    ...accounts.filter((each) => !each.is_active),
  ].map((each) => {
    const label = `${each.name} · ${each.product} · ${each.currency}`;
    return { value: each.id, label: each.is_active ? label : text.closed(label) };
  });
  return (
    <Group justify="space-between" gap="xs">
      <div style={{ flex: "1 1 200px" }}>
        <Text fw={500}>{name}</Text>
        <Text size="sm" c="dimmed">
          {text.transfers(format.count(transfers))}
        </Text>
        {!can_be_alias && <Text size="sm">{text.notAnAlias}</Text>}
      </div>
      <OutsideButton name={each} />
      {can_be_alias && accounts.length > 0 && (
        <Select
          w={{ base: "100%", xs: 300 }}
          aria-label={text.accountFor(name)}
          placeholder={text.pick}
          data={choices}
          value={accountId}
          onChange={onPick}
        />
      )}
    </Group>
  );
}

interface GiveNameProps {
  name: string;
  account: Account;
  onDone: () => void;
}

/** What the name does as an Alias of this Account, and the click that adds it. */
function GiveName({ name, account, onDone }: GiveNameProps) {
  const { cancel, transferNames: text } = useMessages();
  // Once it is saved the Account has it, a moment before the name leaves the list.
  const aliases = account.aliases.includes(name) ? account.aliases : [...account.aliases, name];
  const change = useAliasChange(account, aliases);
  const add = useAddAlias();

  function save() {
    const agreement = change.agree();
    if (agreement === null) {
      return;
    }
    add.mutate(
      { id: account.id, alias: name, ...agreement },
      { onSuccess: onDone, onError: change.refused },
    );
  }

  return (
    <Paper withBorder p="sm">
      <Stack gap="sm">
        {add.error && (
          <Alert color="red" title={text.addFailed}>
            <ErrorText of={add.error} />
          </Alert>
        )}
        {change.changed && <AliasEffect {...change.effect} />}
        <Group>
          <Button loading={change.unseen || add.isPending} onClick={save}>
            {text.add}
          </Button>
          <Button variant="default" disabled={add.isPending} onClick={onDone}>
            {cancel}
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}
