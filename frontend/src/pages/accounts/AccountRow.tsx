import {
  ActionIcon,
  Badge,
  Button,
  type ButtonProps,
  Group,
  Menu,
  Skeleton,
  Table,
  Text,
} from "@mantine/core";
import { Link } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { WIDE, whole } from "../tables";
import type { Account, Balance } from "./queries";

interface AccountRowProps {
  account: Account;
  bankName: string;
  /** Undefined while it is being read, null when it could not be. */
  balance: Balance | null | undefined;
  /** Being closed or reopened. */
  switching: boolean;
  onUpload: () => void;
  onEdit: () => void;
  onSetActive: () => void;
  onDelete: () => void;
}

/** One Account in the list: what it is, what it holds, what can be done with it. */
export function AccountRow({
  account,
  bankName,
  balance,
  switching,
  onUpload,
  onEdit,
  onSetActive,
  onDelete,
}: AccountRowProps) {
  const { accounts: text } = useMessages();
  return (
    <Table.Tr>
      <Table.Td>
        <Group gap="xs">
          {account.name}
          {!account.is_active && (
            <Badge color="gray" variant="light" size="sm" miw="max-content">
              {text.closed}
            </Badge>
          )}
          {account.draft_batch_id && (
            <Badge variant="light" size="sm" miw="max-content">
              {text.draft}
            </Badge>
          )}
        </Group>
        <Text size="xs" c="dimmed" hiddenFrom={WIDE}>
          {[bankName, account.product, account.currency].join(" · ")}
        </Text>
        <StatementButton account={account} onUpload={onUpload} hiddenFrom={WIDE} mt="xs" px="xs" />
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {bankName}
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {account.product}
      </Table.Td>
      <Table.Td visibleFrom={WIDE} style={whole}>
        {account.currency}
      </Table.Td>
      <Table.Td ta="right">
        {balance === undefined ? (
          <Skeleton height={12} width={72} ml="auto" />
        ) : (
          balance && <BalanceFigures balance={balance} />
        )}
      </Table.Td>
      <Table.Td>
        <Group gap="xs" justify="flex-end" wrap="nowrap">
          <StatementButton account={account} onUpload={onUpload} visibleFrom={WIDE} />
          <Menu position="bottom-end">
            <Menu.Target>
              <ActionIcon
                variant="subtle"
                color="gray"
                aria-label={text.actionsFor(account.name)}
                loading={switching}
              >
                ⋯
              </ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={onEdit}>{text.editAction}</Menu.Item>
              <Menu.Item onClick={onSetActive}>
                {account.is_active ? text.closeAction : text.reopenAction}
              </Menu.Item>
              <Menu.Item color="red" onClick={onDelete}>
                {text.deleteAction}
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
        </Group>
      </Table.Td>
    </Table.Tr>
  );
}

/** Leads to the Account's open Draft, or takes its next statement. A closed one has neither. */
function StatementButton({
  account,
  onUpload,
  ...props
}: { account: Account; onUpload: () => void } & ButtonProps) {
  const { accounts: text, upload } = useMessages();
  if (account.draft_batch_id) {
    return (
      <Button size="xs" {...props} component={Link} to={`/uploads/${account.draft_batch_id}`}>
        {text.openDraft}
      </Button>
    );
  }
  return (
    account.is_active && (
      <Button size="xs" variant="light" {...props} onClick={onUpload}>
        {upload.title}
      </Button>
    )
  );
}

/**
 * The Available Balance, the one the banking app shows and the User compared
 * when confirming, with the Booked one under it when the two differ.
 */
function BalanceFigures({ balance }: { balance: Balance }) {
  const { accounts: text } = useMessages();
  const format = useFormat();
  if (!balance.has_history) {
    return (
      <Text size="sm" c="dimmed">
        {text.nothingConfirmed}
      </Text>
    );
  }
  return (
    <>
      <Text size="sm" fw={600} style={whole}>
        {format.money(balance.available, balance.currency)}
      </Text>
      {balance.booked !== balance.available && (
        <Text size="xs" c="dimmed">
          {text.settled(format.money(balance.booked, balance.currency))}
        </Text>
      )}
    </>
  );
}
