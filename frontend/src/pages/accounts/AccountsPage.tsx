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
import { LoadFailed } from "../LoadFailed";
import { WIDE, whole } from "../tables";
import { UploadStatement } from "../uploads/UploadStatement";
import { AccountForm } from "./AccountForm";
import { AccountRow } from "./AccountRow";
import { DeleteAccount } from "./DeleteAccount";
import {
  type Account,
  useAccounts,
  useBalances,
  useInstitutions,
  useUpdateAccount,
} from "./queries";

/**
 * What a panel is about, kept while it slides away. `key` is new each time it
 * opens, so a form never starts with the previous Account's values.
 */
interface Panel<T> {
  opened: boolean;
  key: number;
  about: T;
}

function usePanel<T>(initial: T) {
  const [panel, setPanel] = useState<Panel<T>>({ opened: false, key: 0, about: initial });
  return {
    ...panel,
    open: (about: T) => setPanel(({ key }) => ({ opened: true, key: key + 1, about })),
    close: () => setPanel((last) => ({ ...last, opened: false })),
  };
}

/** The User's Accounts: the list, and the panels that add, edit and delete. */
export function AccountsPage() {
  const { accounts: text, deleteAccount } = useMessages();
  const accounts = useAccounts();
  const balances = useBalances();
  const institutions = useInstitutions();
  const setActive = useUpdateAccount();
  const [showClosed, setShowClosed] = useState(false);
  const form = usePanel<Account | null>(null);
  const deletion = usePanel<Account | null>(null);
  const uploading = usePanel<Account | null>(null);

  // A refusal to close is about that attempt: the next action dismisses it.
  function openPanel(panel: typeof form, account: Account | null) {
    if (setActive.isError) {
      setActive.reset();
    }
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

  const all = accounts.data;
  const shown = showClosed ? all : all.filter((account) => account.is_active);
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

      {all.length > 0 && balances.error && (
        <LoadFailed
          title={text.balancesLoadFailed}
          error={balances.error}
          retrying={balances.isFetching}
          onRetry={() => balances.refetch()}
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
                  switching={setActive.isPending && setActive.variables.id === account.id}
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
