import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Center,
  Drawer,
  EmptyState,
  Group,
  Loader,
  Menu,
  Modal,
  Stack,
  Switch,
  Table,
  Title,
} from "@mantine/core";
import { useState } from "react";
import { ErrorText, useMessages } from "../../i18n";
import { AccountForm } from "./AccountForm";
import { DeleteAccount } from "./DeleteAccount";
import { type Account, useAccounts, useInstitutions, useUpdateAccount } from "./queries";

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
  const { accounts: text, deleteAccount, tryAgain } = useMessages();
  const accounts = useAccounts();
  const institutions = useInstitutions();
  const setActive = useUpdateAccount();
  const [showClosed, setShowClosed] = useState(false);
  const form = usePanel<Account | null>(null);
  const deletion = usePanel<Account | null>(null);

  // A refusal to close is about that attempt: the next action dismisses it.
  function openPanel(panel: typeof form, account: Account | null) {
    if (setActive.isError) {
      setActive.reset();
    }
    panel.open(account);
  }

  if (accounts.data === undefined) {
    return accounts.error ? (
      <Alert color="red" title={text.loadFailed}>
        <Stack align="flex-start">
          <ErrorText of={accounts.error} />
          <Button
            size="xs"
            variant="default"
            loading={accounts.isFetching}
            onClick={() => accounts.refetch()}
          >
            {tryAgain}
          </Button>
        </Stack>
      </Alert>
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
    <Stack>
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

      {all.length === 0 && (
        <EmptyState py="xl" title={text.none} description={text.noneHint}>
          <EmptyState.Actions>{addButton}</EmptyState.Actions>
        </EmptyState>
      )}
      {all.length > 0 && shown.length === 0 && (
        <EmptyState py="xl" title={text.allClosed} description={text.allClosedHint} />
      )}
      {shown.length > 0 && (
        // A long name scrolls the table, never the page.
        <Table.ScrollContainer minWidth={0}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{text.name}</Table.Th>
                <Table.Th>{text.bank}</Table.Th>
                <Table.Th>{text.product}</Table.Th>
                <Table.Th>{text.currency}</Table.Th>
                <Table.Th aria-label={text.actions} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {shown.map((account) => (
                <Table.Tr key={account.id}>
                  <Table.Td>
                    <Group gap="xs">
                      {account.name}
                      {!account.is_active && (
                        <Badge color="gray" variant="light" size="sm" miw="max-content">
                          {text.closed}
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>{bankName(account)}</Table.Td>
                  <Table.Td>{account.product}</Table.Td>
                  <Table.Td>{account.currency}</Table.Td>
                  <Table.Td ta="right">
                    <Menu position="bottom-end">
                      <Menu.Target>
                        <ActionIcon
                          variant="subtle"
                          color="gray"
                          aria-label={text.actionsFor(account.name)}
                          loading={setActive.isPending && setActive.variables.id === account.id}
                        >
                          ⋯
                        </ActionIcon>
                      </Menu.Target>
                      <Menu.Dropdown>
                        <Menu.Item onClick={() => openPanel(form, account)}>
                          {text.editAction}
                        </Menu.Item>
                        <Menu.Item
                          onClick={() =>
                            setActive.mutate({ id: account.id, is_active: !account.is_active })
                          }
                        >
                          {account.is_active ? text.closeAction : text.reopenAction}
                        </Menu.Item>
                        <Menu.Item color="red" onClick={() => openPanel(deletion, account)}>
                          {text.deleteAction}
                        </Menu.Item>
                      </Menu.Dropdown>
                    </Menu>
                  </Table.Td>
                </Table.Tr>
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

      <Modal opened={deletion.opened} onClose={deletion.close} title={deleteAccount.title} centered>
        {deletion.about && (
          <DeleteAccount key={deletion.key} account={deletion.about} onDone={deletion.close} />
        )}
      </Modal>
    </Stack>
  );
}
