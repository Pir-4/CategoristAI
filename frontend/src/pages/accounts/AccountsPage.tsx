import {
  ActionIcon,
  Alert,
  Button,
  Center,
  Drawer,
  EmptyState,
  Group,
  Loader,
  Menu,
  Stack,
  Table,
  Title,
} from "@mantine/core";
import { useState } from "react";
import { AccountForm } from "./AccountForm";
import { type Account, useAccounts, useInstitutions } from "./queries";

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

/** The User's Accounts: the list, and the panels that add and edit. */
export function AccountsPage() {
  const accounts = useAccounts();
  const institutions = useInstitutions();
  const form = usePanel<Account | null>(null);

  if (accounts.data === undefined) {
    return accounts.error ? (
      <Alert color="red" title="Could not load your accounts">
        <Stack align="flex-start">
          {accounts.error.message}
          <Button
            size="xs"
            variant="default"
            loading={accounts.isFetching}
            onClick={() => accounts.refetch()}
          >
            Try again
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
  const bankName = (account: Account) =>
    institutions.data?.find((each) => each.institution === account.institution)?.name ??
    account.institution;
  const addButton = <Button onClick={() => form.open(null)}>Add account</Button>;

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Accounts</Title>
        {all.length > 0 && addButton}
      </Group>

      {all.length === 0 && (
        <EmptyState
          py="xl"
          title="No accounts yet"
          description="Add the first account you want to track: a current account, or a single savings pocket."
        >
          <EmptyState.Actions>{addButton}</EmptyState.Actions>
        </EmptyState>
      )}
      {all.length > 0 && (
        // A long name scrolls the table, never the page.
        <Table.ScrollContainer minWidth={0}>
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Bank</Table.Th>
                <Table.Th>Product</Table.Th>
                <Table.Th>Currency</Table.Th>
                <Table.Th aria-label="Actions" />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {all.map((account) => (
                <Table.Tr key={account.id}>
                  <Table.Td>{account.name}</Table.Td>
                  <Table.Td>{bankName(account)}</Table.Td>
                  <Table.Td>{account.product}</Table.Td>
                  <Table.Td>{account.currency}</Table.Td>
                  <Table.Td ta="right">
                    <Menu position="bottom-end">
                      <Menu.Target>
                        <ActionIcon
                          variant="subtle"
                          color="gray"
                          aria-label={`Actions for ${account.name}`}
                        >
                          ⋯
                        </ActionIcon>
                      </Menu.Target>
                      <Menu.Dropdown>
                        <Menu.Item onClick={() => form.open(account)}>Edit</Menu.Item>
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
        title={form.about ? "Edit account" : "Add account"}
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
          <Alert color="red" title="Could not load the banks">
            {institutions.error.message}
          </Alert>
        ) : (
          <Loader />
        )}
      </Drawer>
    </Stack>
  );
}
