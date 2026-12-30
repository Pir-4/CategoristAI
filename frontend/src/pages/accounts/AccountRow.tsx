import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  type ButtonProps,
  Group,
  Menu,
  Skeleton,
  Table,
  Text,
} from "@mantine/core";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { Grip, type useDragging } from "../arranging";
import { WIDE, whole } from "../tables";
import { BalanceFigures } from "./BalanceFigures";
import { leftToFilePath } from "./leftToFileView";
import type { Account, Balance } from "./queries";

type Dragging = ReturnType<typeof useDragging<Account>>;

interface AccountRowProps {
  account: Account;
  bankName: string;
  /** Undefined while it is being read, null when it could not be. */
  balance: Balance | null | undefined;
  /** How many of its Transactions have no Category yet; undefined while that is not known. */
  leftToFile: number | undefined;
  /** Being closed or reopened. */
  switching: boolean;
  /** Null when there is nowhere to drag it. */
  drag: ReturnType<Dragging["source"]> | null;
  landing: ReturnType<Dragging["target"]>;
  /** The menu's way to move it up and down. */
  moveItems: ReactNode;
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
  leftToFile,
  switching,
  drag,
  landing,
  moveItems,
  onUpload,
  onEdit,
  onSetActive,
  onDelete,
}: AccountRowProps) {
  const { accounts: text, leftToFile: labels } = useMessages();
  const format = useFormat();
  return (
    <Table.Tr {...drag} {...landing} style={{ ...drag?.style, ...landing.style }}>
      <Table.Td>
        <Group gap="xs">
          {drag && <Grip />}
          {/* A link is dragged by itself, as an address, unless told not to. */}
          <Anchor
            component={Link}
            to={`/accounts/${account.id}`}
            inherit
            fw={500}
            draggable={false}
          >
            {account.name}
          </Anchor>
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
        {!!leftToFile && (
          <Anchor component={Link} to={leftToFilePath(account.id)} size="xs" display="block">
            {labels.count(format.count(leftToFile))}
          </Anchor>
        )}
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
              {moveItems}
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
