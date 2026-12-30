import {
  Alert,
  Button,
  Center,
  Drawer,
  EmptyState,
  Group,
  Loader,
  Modal,
  Stack,
  Switch,
  Table,
  Title,
} from "@mantine/core";
import { useState } from "react";
import { ErrorText, useMessages } from "../../i18n";
import { after, MoveItems, placed, staysAt, useDragging } from "../arranging";
import { LoadFailed } from "../LoadFailed";
import { WIDE, whole } from "../tables";
import { UploadStatement } from "../uploads/UploadStatement";
import { usePanel } from "../usePanel";
import { AccountForm } from "./AccountForm";
import { AccountRow } from "./AccountRow";
import { DeleteAccount } from "./DeleteAccount";
import {
  type Account,
  useAccounts,
  useBalances,
  useInstitutions,
  useLeftToFileCounts,
  usePlaceAccount,
  useUpdateAccount,
} from "./queries";

/** The User's Accounts: the list, and the panels that add, edit and delete. */
export function AccountsPage() {
  const { arranging, accounts: text, deleteAccount, leftToFile } = useMessages();
  const accounts = useAccounts();
  const balances = useBalances();
  const counts = useLeftToFileCounts();
  const institutions = useInstitutions();
  const setActive = useUpdateAccount();
  const place = usePlaceAccount();
  const { dragged, source, target } = useDragging<Account>(!place.isPending);
  const [showClosed, setShowClosed] = useState(false);
  const form = usePanel<Account | null>(null);
  const deletion = usePanel<Account | null>(null);
  const uploading = usePanel<Account | null>(null);

  // A refusal to close or to move one is about that attempt: the next action
  // dismisses it.
  function forgetRefusals() {
    if (setActive.isError) {
      setActive.reset();
    }
    if (place.isError) {
      place.reset();
    }
  }

  function openPanel(panel: typeof form, account: Account | null) {
    forgetRefusals();
    panel.open(account);
  }

  if (accounts.data === undefined) {
    return accounts.error ? (
      <LoadFailed
        title={text.loadFailed}
        error={accounts.error}
        retrying={accounts.isFetching}
        onRetry={() => accounts.refetch()}
      />
    ) : (
      <Center py="xl">
        <Loader />
      </Center>
    );
  }

  // What is moved is shown in its new place while that is being saved, and goes
  // back by itself if it is refused.
  const moved = place.isPending && accounts.data.find((each) => each.id === place.variables.id);
  const all = moved ? placed(accounts.data, moved, place.variables.before_id) : accounts.data;
  const shown = showClosed ? all : all.filter((account) => account.is_active);
  function putBefore(account: Account, beforeId: string | null) {
    forgetRefusals();
    place.mutate({ id: account.id, before_id: beforeId });
  }
  const landingOn = (row: Account) =>
    target(row.id, (account, half) => {
      const beforeId = half === "top" ? row.id : after(all, row.id);
      return staysAt(all, account.id, beforeId)
        ? null
        : { at: half, drop: () => putBefore(account, beforeId) };
    });
  const bankName = (account: Account) =>
    institutions.data?.find((each) => each.institution === account.institution)?.name ??
    account.institution;
  const addButton = <Button onClick={() => openPanel(form, null)}>{text.add}</Button>;

  return (
    // An Account's name can be one long word: it breaks rather than widen the page.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Group justify="space-between">
        <Title order={2}>{text.title}</Title>
        {all.length > 0 && (
          <Group>
            <Switch
              label={text.showClosed}
              checked={showClosed}
              onChange={(event) => setShowClosed(event.currentTarget.checked)}
            />
            {addButton}
          </Group>
        )}
      </Group>

      {setActive.error && (
        <Alert
          color="red"
          title={(setActive.variables?.is_active ? text.reopenFailed : text.closeFailed)(
            all.find((account) => account.id === setActive.variables?.id)?.name,
          )}
          withCloseButton
          onClose={() => setActive.reset()}
        >
          <ErrorText of={setActive.error} />
        </Alert>
      )}

      {place.error && (
        <Alert color="red" title={arranging.failed} withCloseButton onClose={() => place.reset()}>
          <ErrorText of={place.error} />
        </Alert>
      )}

      {all.length > 0 && balances.error && (
        <LoadFailed
          title={text.balancesLoadFailed}
          error={balances.error}
          retrying={balances.isFetching}
          onRetry={() => balances.refetch()}
        />
      )}

      {all.length > 0 && counts.error && (
        <LoadFailed
          title={leftToFile.countFailed}
          error={counts.error}
          retrying={counts.isFetching}
          onRetry={() => counts.refetch()}
        />
      )}

      {all.length === 0 && (
        <EmptyState py="xl" title={text.none} description={text.noneHint}>
          <EmptyState.Actions>{addButton}</EmptyState.Actions>
        </EmptyState>
      )}
      {all.length > 0 && shown.length === 0 && (
        <EmptyState py="xl" title={text.allClosed} description={text.allClosedHint} />
      )}
      {shown.length > 0 && (
        // A phone holds every row whole; only a figure of ten digits scrolls, and never the page.
        <Table.ScrollContainer minWidth={0}>
          <Table verticalSpacing="sm">
            <Table.Thead style={whole}>
              <Table.Tr>
                <Table.Th>{text.name}</Table.Th>
                <Table.Th visibleFrom={WIDE}>{text.bank}</Table.Th>
                <Table.Th visibleFrom={WIDE}>{text.product}</Table.Th>
                <Table.Th visibleFrom={WIDE}>{text.currency}</Table.Th>
                <Table.Th ta="right">{text.balance}</Table.Th>
                <Table.Th aria-label={text.actions} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {shown.map((account) => (
                <AccountRow
                  key={account.id}
                  account={account}
                  bankName={bankName(account)}
                  balance={
                    // While they cannot be read, none is shown: the last ones may be out of date.
                    balances.error ? null : balances.data?.get(account.id)
                  }
                  leftToFile={counts.error ? undefined : counts.data?.get(account.id)}
                  switching={setActive.isPending && setActive.variables.id === account.id}
                  drag={
                    shown.length > 1
                      ? source(account, account.name, dragged?.id === account.id)
                      : null
                  }
                  landing={landingOn(account)}
                  moveItems={
                    <MoveItems
                      rows={all}
                      shown={shown}
                      id={account.id}
                      onPlace={place.isPending ? null : (beforeId) => putBefore(account, beforeId)}
                    />
                  }
                  onUpload={() => openPanel(uploading, account)}
                  onEdit={() => openPanel(form, account)}
                  onSetActive={() =>
                    setActive.mutate({ id: account.id, is_active: !account.is_active })
                  }
                  onDelete={() => openPanel(deletion, account)}
                />
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}

      <Drawer
        opened={form.opened}
        onClose={form.close}
        position="right"
        title={form.about ? text.edit : text.add}
        // Light enough to keep reading the list beside the panel.
        overlayProps={{ backgroundOpacity: 0.15 }}
      >
        {institutions.data ? (
          <AccountForm
            key={form.key}
            account={form.about}
            accounts={all}
            institutions={institutions.data}
            onSaved={form.close}
            onCancel={form.close}
          />
        ) : institutions.error ? (
          <Alert color="red" title={text.banksLoadFailed}>
            <ErrorText of={institutions.error} />
          </Alert>
        ) : (
          <Loader />
        )}
      </Drawer>

      {uploading.about && (
        <UploadStatement
          key={uploading.key}
          opened={uploading.opened}
          account={uploading.about}
          onClose={uploading.close}
        />
      )}

      <Modal opened={deletion.opened} onClose={deletion.close} title={deleteAccount.title} centered>
        {deletion.about && (
          <DeleteAccount key={deletion.key} account={deletion.about} onDone={deletion.close} />
        )}
      </Modal>
    </Stack>
  );
}
