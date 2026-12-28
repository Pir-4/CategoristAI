import {
  Alert,
  Button,
  Center,
  Drawer,
  EmptyState,
  Group,
  Loader,
  Stack,
  Table,
  Title,
} from "@mantine/core";
import { useState } from "react";
import { AccountForm } from "./AccountForm";
import { type Account, useAccounts, useInstitutions } from "./queries";

/** `key` is new each time it opens, so a form never starts with the last one's values. */
function usePanel() {
  const [panel, setPanel] = useState({ opened: false, key: 0 });
  return {
    ...panel,
    open: () => setPanel(({ key }) => ({ opened: true, key: key + 1 })),
    close: () => setPanel((last) => ({ ...last, opened: false })),
  };
}

/** The User's Accounts: the list, and the panel that adds one. */
export function AccountsPage() {
  const accounts = useAccounts();
  const institutions = useInstitutions();
  const form = usePanel();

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
  const addButton = <Button onClick={form.open}>Add account</Button>;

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
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {all.map((account) => (
                <Table.Tr key={account.id}>
                  <Table.Td>{account.name}</Table.Td>
                  <Table.Td>{bankName(account)}</Table.Td>
                  <Table.Td>{account.product}</Table.Td>
                  <Table.Td>{account.currency}</Table.Td>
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
        title="Add account"
        // Light enough to keep reading the list beside the panel.
        overlayProps={{ backgroundOpacity: 0.15 }}
      >
        {institutions.data ? (
          <AccountForm
            key={form.key}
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
