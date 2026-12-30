import { Alert, Button, Group, Loader, Select, Stack, Text } from "@mantine/core";
import { useState } from "react";
import type { Schemas } from "../../api";
import { ErrorText, useFormat, useMessages } from "../../i18n";
import { useAccounts, useLeftToFileEverywhere } from "../accounts/queries";
import { canBeSplit } from "../accounts/TransactionCategory";
import { LoadFailed } from "../LoadFailed";
import { whole } from "../tables";
import { useAddTransfer, useRemoveTransfer } from "./queries";

type Transaction = Schemas["TransactionResponse"];

interface TransferTextProps {
  transfer: Transaction;
  currency: Schemas["Currency"];
  /** Says which Account it is from. */
  withAccount: boolean;
}

function TransferText({ transfer, currency, withAccount }: TransferTextProps) {
  const format = useFormat();
  const accounts = useAccounts();
  const account = accounts.data?.find((each) => each.id === transfer.account_id);
  return (
    <Group justify="space-between" wrap="nowrap" align="flex-start" w="100%">
      <div>
        <Text size="sm">{transfer.merchant}</Text>
        <Text size="xs" c="dimmed">
          {[format.moment(transfer.start_date), withAccount && account?.name]
            .filter(Boolean)
            .join(" · ")}
        </Text>
      </div>
      <Text size="sm" style={whole}>
        {format.money(transfer.amount, currency)}
      </Text>
    </Group>
  );
}

interface SplitTransferProps extends TransferTextProps {
  /** The Reimbursement it is in, or null while it is only chosen for one. */
  reimbursementId: string | null;
  canBeTakenOut: boolean;
  onTakenOut: () => void;
}

/** One transfer of a split, and the way to take it out. */
export function SplitTransfer({
  reimbursementId,
  canBeTakenOut,
  onTakenOut,
  ...shown
}: SplitTransferProps) {
  const { transfer, currency } = shown;
  const { split: text } = useMessages();
  const format = useFormat();
  const remove = useRemoveTransfer();
  const amount = format.money(transfer.amount.replace("-", ""), currency);

  function takeOut() {
    if (reimbursementId === null) {
      onTakenOut();
    } else {
      remove.mutate({ reimbursementId, transfer }, { onSuccess: onTakenOut });
    }
  }

  return (
    <Stack gap={4}>
      <TransferText {...shown} />
      {remove.error && (
        <Alert color="red" title={text.takeOutFailed}>
          <ErrorText of={remove.error} />
        </Alert>
      )}
      {canBeTakenOut && (
        <Button
          size="compact-xs"
          variant="default"
          w="fit-content"
          aria-label={text.takeOutOf([transfer.merchant, amount].filter(Boolean).join(", "))}
          loading={remove.isPending}
          onClick={takeOut}
        >
          {text.takeOut}
        </Button>
      )}
    </Stack>
  );
}

interface AddTransferProps {
  /** The Reimbursement to add to, or null while there is none: nothing is sent then. */
  reimbursementId: string | null;
  /** The ones it has already. */
  transfers: Transaction[];
  currency: Schemas["Currency"];
  onAdded: (transfer: Transaction) => void;
}

/** Offers another transfer for the same purchases: a top-up after a shortfall. */
export function AddTransfer(props: AddTransferProps) {
  const { cancel, split: text } = useMessages();
  const [choosing, setChoosing] = useState(false);
  if (!choosing) {
    return (
      <Button size="xs" variant="default" w="fit-content" onClick={() => setChoosing(true)}>
        {text.addTransfer}
      </Button>
    );
  }
  return (
    <Stack gap="xs">
      <TransferPicker
        {...props}
        onAdded={(transfer) => {
          setChoosing(false);
          props.onAdded(transfer);
        }}
      />
      <Button size="xs" variant="default" w="fit-content" onClick={() => setChoosing(false)}>
        {cancel}
      </Button>
    </Stack>
  );
}

function TransferPicker({ reimbursementId, transfers, currency, onAdded }: AddTransferProps) {
  const { split: text } = useMessages();
  const format = useFormat();
  const left = useLeftToFileEverywhere();
  const accounts = useAccounts();
  const add = useAddTransfer();

  if (left.data === undefined || accounts.data === undefined) {
    const error = left.error ?? accounts.error;
    return error ? (
      <LoadFailed
        title={text.transfersLoadFailed}
        error={error}
        retrying={left.isFetching || accounts.isFetching}
        onRetry={() => Promise.all([left.refetch(), accounts.refetch()])}
      />
    ) : (
      <Loader size="sm" />
    );
  }

  const sameCurrency = new Set(
    accounts.data.filter((each) => each.currency === currency).map((each) => each.id),
  );
  // What is left to file is the backend's rule, and so is the order.
  const offered = left.data.filter(
    (each) =>
      canBeSplit(each) &&
      each.reimbursement_id === null &&
      sameCurrency.has(each.account_id) &&
      !transfers.some((taken) => taken.id === each.id),
  );
  if (offered.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        {text.noTransfers}
      </Text>
    );
  }

  function choose(id: string | null) {
    const transfer = offered.find((each) => each.id === id);
    if (transfer === undefined) {
      return;
    }
    if (reimbursementId === null) {
      onAdded(transfer);
    } else {
      add.mutate(
        { reimbursementId, transfer },
        {
          onSuccess: () => onAdded(transfer),
          // Filed or split elsewhere meanwhile, perhaps.
          onError: () => left.refetch(),
        },
      );
    }
  }

  return (
    <Select
      label={text.addTransfer}
      description={text.addTransferHint}
      searchable
      autoFocus
      defaultDropdownOpened
      selectFirstOptionOnChange
      nothingFoundMessage={text.noTransferFound}
      // Each choice is an action, not a value to keep.
      value={null}
      onChange={choose}
      readOnly={add.isPending}
      rightSection={add.isPending ? <Loader size="xs" /> : undefined}
      error={
        add.error && (
          <>
            {text.addTransferFailed}: <ErrorText of={add.error} />
          </>
        )
      }
      // The label is what the search looks in.
      data={offered.map((each) => ({
        value: each.id,
        label: [
          each.merchant,
          format.money(each.amount.replace("-", ""), currency),
          format.moment(each.start_date),
          accounts.data.find((account) => account.id === each.account_id)?.name,
        ]
          .filter(Boolean)
          .join(" · "),
      }))}
      renderOption={({ option }) => {
        const transfer = offered.find((each) => each.id === option.value);
        return transfer && <TransferText transfer={transfer} currency={currency} withAccount />;
      }}
    />
  );
}
