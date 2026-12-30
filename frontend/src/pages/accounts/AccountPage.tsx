import {
  Anchor,
  Badge,
  Button,
  Center,
  EmptyState,
  Group,
  Loader,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { Link, useParams } from "react-router";
import { useFormat, useMessages } from "../../i18n";
import { useCategories } from "../categories/queries";
import { LoadFailed } from "../LoadFailed";
import { TransactionTable } from "../TransactionTable";
import { pendingIn } from "./BalanceFigures";
import {
  type Account,
  useAccountHistory,
  useAccounts,
  useBalances,
  useInstitutions,
} from "./queries";

/** One Account at an address of its own: what it holds, and the Transactions behind that. */
export function AccountPage() {
  const { accountId = "" } = useParams();
  const { accounts: labels, accountPage: text } = useMessages();
  const accounts = useAccounts();

  if (accounts.data === undefined) {
    return accounts.error ? (
      <LoadFailed
        title={labels.loadFailed}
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
  const account = accounts.data.find((each) => each.id === accountId);
  if (account === undefined) {
    return (
      <EmptyState py="xl" title={text.missing} description={text.missingWhy}>
        <EmptyState.Actions>
          <Button component={Link} to="/accounts">
            {text.toAccounts}
          </Button>
        </EmptyState.Actions>
      </EmptyState>
    );
  }
  return (
    // An Account's name can be one long word: it breaks rather than widen the page.
    <Stack gap="xl" style={{ overflowWrap: "anywhere" }}>
      <AccountHeader account={account} />
      <History account={account} />
    </Stack>
  );
}

function AccountHeader({ account }: { account: Account }) {
  const { accounts: labels, accountPage: text } = useMessages();
  const institutions = useInstitutions();
  const bank = institutions.data?.find((each) => each.institution === account.institution);
  return (
    <Stack gap="xs">
      <Anchor component={Link} to="/accounts" size="sm">
        ← {text.toAccounts}
      </Anchor>
      <Group gap="sm">
        <Title order={2}>{account.name}</Title>
        {!account.is_active && (
          <Badge color="gray" variant="light" miw="max-content">
            {labels.closed}
          </Badge>
        )}
      </Group>
      <Text c="dimmed">
        {[bank?.name ?? account.institution, account.product, account.currency].join(" · ")}
      </Text>
      <AccountBalance account={account} />
      {account.draft_batch_id && (
        <Group gap="sm">
          <Text size="sm">{text.draftApart}</Text>
          <Button size="xs" component={Link} to={`/uploads/${account.draft_batch_id}`}>
            {labels.openDraft}
          </Button>
        </Group>
      )}
    </Stack>
  );
}

/** The Balance, and in words why it differs from what the bank has booked. */
function AccountBalance({ account }: { account: Account }) {
  const { accounts: labels, accountPage: text } = useMessages();
  const format = useFormat();
  const balances = useBalances();
  if (balances.error) {
    return (
      <LoadFailed
        title={labels.balancesLoadFailed}
        error={balances.error}
        retrying={balances.isFetching}
        onRetry={() => balances.refetch()}
      />
    );
  }
  const balance = balances.data?.get(account.id);
  if (!balance?.has_history) {
    return null;
  }
  const pending = pendingIn(balance);
  return (
    <div>
      <Text size="xl" fw={700}>
        {format.money(balance.available, balance.currency)}
      </Text>
      {pending !== null && (
        <Text size="sm" c="dimmed">
          {text.pendingWhy(
            format.money(pending, balance.currency),
            format.money(balance.booked, balance.currency),
          )}
        </Text>
      )}
    </div>
  );
}

function History({ account }: { account: Account }) {
  const { accountPage: text, categories: labels } = useMessages();
  const history = useAccountHistory(account.id);
  const categories = useCategories();
  return (
    <Stack gap="sm">
      <Title order={3}>{text.transactions}</Title>
      {history.data === undefined ? (
        history.error ? (
          <LoadFailed
            title={text.loadFailed}
            error={history.error}
            retrying={history.isFetching}
            onRetry={() => history.refetch()}
          />
        ) : (
          <Center py="xl">
            <Loader />
          </Center>
        )
      ) : history.data.length === 0 ? (
        <Text>{text.none}</Text>
      ) : (
        <>
          {categories.data === undefined && categories.error && (
            <LoadFailed
              title={labels.loadFailed}
              error={categories.error}
              retrying={categories.isFetching}
              onRetry={() => categories.refetch()}
            />
          )}
          <TransactionTable rows={history.data} currency={account.currency} />
        </>
      )}
    </Stack>
  );
}
