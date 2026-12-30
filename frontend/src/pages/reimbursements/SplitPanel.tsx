import { Alert, Button, Center, Divider, Group, List, Loader, Stack, Text } from "@mantine/core";
import { useRef, useState } from "react";
import type { Schemas } from "../../api";
import { ErrorText, useFormat, useMessages } from "../../i18n";
import { useUpdateTransaction } from "../accounts/queries";
import { useCategories } from "../categories/queries";
import { LoadFailed } from "../LoadFailed";
import { whole } from "../tables";
import { subtract } from "../uploads/money";
import { PurchaseForm } from "./PurchaseForm";
import {
  type Purchase,
  type Reimbursement,
  useDeletePurchase,
  useDissolveReimbursement,
  useReimbursements,
} from "./queries";

type Transaction = Schemas["TransactionResponse"];

interface SplitPanelProps {
  /** The transfer it was opened from, as it now stands. */
  transfer: Transaction;
  currency: Schemas["Currency"];
  onDone: () => void;
}

/** The purchases a transfer paid for (GLOSSARY: Reimbursement): read, entered, corrected, undone. */
export function SplitPanel({ transfer, currency, onDone }: SplitPanelProps) {
  const { split: text } = useMessages();
  const reimbursements = useReimbursements();

  if (transfer.category_id !== null) {
    return <ClearFirst transfer={transfer} onCancel={onDone} />;
  }
  // Waited for even when there is no split yet: the one made here joins the list.
  if (reimbursements.data === undefined) {
    return reimbursements.error ? (
      <LoadFailed
        title={text.loadFailed}
        error={reimbursements.error}
        retrying={reimbursements.isFetching}
        onRetry={() => reimbursements.refetch()}
      />
    ) : (
      <Waiting />
    );
  }
  if (transfer.reimbursement_id === null) {
    return (
      <Split
        saved={null}
        transfers={[transfer]}
        purchases={[]}
        currency={currency}
        onDone={onDone}
      />
    );
  }
  const saved = reimbursements.data.find((each) => each.id === transfer.reimbursement_id);
  if (saved === undefined) {
    // Made in another tab, and not read here yet; or undone there.
    return reimbursements.isFetching ? <Waiting /> : <Text>{text.gone}</Text>;
  }
  return (
    <Split
      saved={saved}
      transfers={saved.transfers}
      purchases={saved.purchases}
      currency={currency}
      onDone={onDone}
    />
  );
}

function Waiting() {
  return (
    <Center py="xl">
      <Loader />
    </Center>
  );
}

/** A Category chosen earlier is never taken away silently (ADR-0005). */
function ClearFirst({ transfer, onCancel }: { transfer: Transaction; onCancel: () => void }) {
  const { cancel, split: text } = useMessages();
  const categories = useCategories();
  const update = useUpdateTransaction(transfer.id);
  const filed = categories.data?.find((each) => each.id === transfer.category_id);
  return (
    <Stack>
      <Text>{text.filed(filed?.name)}</Text>
      {update.error && (
        <Alert color="red" title={text.clearFailed}>
          <ErrorText of={update.error} />
        </Alert>
      )}
      <Group>
        <Button loading={update.isPending} onClick={() => update.mutate({ category_id: null })}>
          {text.clear}
        </Button>
        <Button variant="default" onClick={onCancel}>
          {cancel}
        </Button>
      </Group>
    </Stack>
  );
}

interface SplitProps {
  /** Null until the first purchase is saved: nothing is stored before that. */
  saved: Reimbursement | null;
  transfers: Transaction[];
  purchases: Purchase[];
  currency: Schemas["Currency"];
  onDone: () => void;
}

function Split({ saved, transfers, purchases, currency, onDone }: SplitProps) {
  const { split: text } = useMessages();
  const format = useFormat();
  const [editing, setEditing] = useState<string | null>(null);
  // The purchase whose form was closed: the focus goes back to its button.
  const [edited, setEdited] = useState<string | null>(null);
  // A new form for each purchase added.
  const [added, setAdded] = useState(0);
  const amount = useRef<HTMLInputElement>(null);

  const total =
    saved?.transfers_total ?? transfers.reduce((sum, t) => subtract(sum, t.amount), "0");
  const remainder = saved?.remainder ?? total;
  const settled = saved?.settled ?? false;
  // The Purchase Day of the earliest transfer, as the backend takes it.
  const [earliest = ""] = transfers.map((each) => each.start_date).sort();
  const form = {
    reimbursementId: saved?.id ?? null,
    transferIds: transfers.map((each) => each.id),
    day: earliest.slice(0, 10),
  };

  function closeEditing() {
    setEdited(editing);
    setEditing(null);
  }

  return (
    // A name can be one long word: it breaks rather than widen the panel.
    <Stack style={{ overflowWrap: "anywhere" }}>
      <Text size="sm" c="dimmed">
        {text.why}
      </Text>
      {transfers.map((each) => (
        <Group key={each.id} justify="space-between" wrap="nowrap" align="flex-start">
          <div>
            <Text size="sm">{each.merchant}</Text>
            <Text size="xs" c="dimmed">
              {format.moment(each.start_date)}
            </Text>
          </div>
          <Text size="sm" style={whole}>
            {format.money(each.amount, currency)}
          </Text>
        </Group>
      ))}
      <Text fw={700} aria-live="polite">
        {settled
          ? text.nothingLeft(format.money(total, currency))
          : text.leftOf(format.money(remainder, currency), format.money(total, currency))}
      </Text>

      {saved && purchases.length > 0 && (
        <List listStyleType="none" spacing="sm" styles={{ itemWrapper: { width: "100%" } }}>
          {purchases.map((each) => (
            <List.Item key={each.id} styles={{ itemLabel: { width: "100%" } }}>
              {editing === each.id ? (
                <PurchaseForm
                  {...form}
                  purchase={each}
                  onSaved={closeEditing}
                  onCancel={closeEditing}
                />
              ) : (
                <PurchaseRow
                  purchase={each}
                  of={saved}
                  takesFocus={edited === each.id}
                  onEdit={() => setEditing(each.id)}
                  // Its buttons are gone. A form that was not there takes the focus itself.
                  onDeleted={() => amount.current?.focus()}
                />
              )}
            </List.Item>
          ))}
        </List>
      )}

      {editing === null && !settled && (
        <>
          <Divider />
          <PurchaseForm
            key={added}
            ref={amount}
            {...form}
            purchase={null}
            onSaved={() => setAdded(added + 1)}
          />
        </>
      )}
      {settled && editing === null && (
        <Button autoFocus={edited === null} onClick={onDone}>
          {text.finish}
        </Button>
      )}
      {saved && editing === null && (
        <>
          <Divider />
          <UndoSplit of={saved} onDone={onDone} />
        </>
      )}
    </Stack>
  );
}

interface PurchaseRowProps {
  purchase: Purchase;
  of: Reimbursement;
  takesFocus: boolean;
  onEdit: () => void;
  onDeleted: () => void;
}

function PurchaseRow({
  purchase,
  of: reimbursement,
  takesFocus,
  onEdit,
  onDeleted,
}: PurchaseRowProps) {
  const { split: text } = useMessages();
  const format = useFormat();
  const categories = useCategories();
  const remove = useDeletePurchase();
  const dissolve = useDissolveReimbursement();

  const category = categories.data?.find((each) => each.id === purchase.category_id)?.name ?? "";
  const amount = format.money(purchase.amount, reimbursement.currency);
  const name = [category, amount].filter(Boolean).join(", ");
  const error = remove.error ?? dissolve.error;

  function deleteIt() {
    if (reimbursement.purchases.length > 1) {
      remove.mutate(
        { reimbursementId: reimbursement.id, id: purchase.id },
        { onSuccess: onDeleted },
      );
    } else {
      // Without a purchase it would only stand in the way of filing the transfer.
      dissolve.mutate(reimbursement, { onSuccess: onDeleted });
    }
  }

  return (
    <Stack gap={4}>
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <div>
          <Text size="sm" fw={500}>
            {category}
          </Text>
          <Text size="xs" c="dimmed">
            {[format.day(purchase.date), purchase.merchant, purchase.description]
              .filter(Boolean)
              .join(" · ")}
          </Text>
        </div>
        <Text size="sm" style={whole}>
          {amount}
        </Text>
      </Group>
      {error && (
        <Alert color="red" title={text.deleteFailed}>
          <ErrorText of={error} />
        </Alert>
      )}
      <Group gap="xs">
        <Button
          size="compact-xs"
          variant="default"
          autoFocus={takesFocus}
          aria-label={text.editOf(name)}
          onClick={onEdit}
        >
          {text.edit}
        </Button>
        <Button
          size="compact-xs"
          variant="default"
          aria-label={text.deleteOf(name)}
          loading={remove.isPending || dissolve.isPending}
          onClick={deleteIt}
        >
          {text.delete}
        </Button>
      </Group>
    </Stack>
  );
}

/** Asks before the whole split goes, and says that its purchases go with it. */
function UndoSplit({ of: reimbursement, onDone }: { of: Reimbursement; onDone: () => void }) {
  const { cancel, split: text } = useMessages();
  const [asking, setAsking] = useState(false);
  const dissolve = useDissolveReimbursement();
  if (!asking) {
    return (
      <Button variant="subtle" color="red" w="fit-content" onClick={() => setAsking(true)}>
        {text.undo}
      </Button>
    );
  }
  return (
    <Alert color="red" title={text.undo}>
      <Stack gap="sm">
        <Text size="sm">{text.undoWhat}</Text>
        {dissolve.error && (
          <Text size="sm" c="red" role="alert">
            {text.undoFailed}: <ErrorText of={dissolve.error} />
          </Text>
        )}
        <Group>
          <Button
            size="xs"
            color="red"
            loading={dissolve.isPending}
            onClick={() => dissolve.mutate(reimbursement, { onSuccess: onDone })}
          >
            {text.undoConfirm}
          </Button>
          {/* The button that asked is gone: the focus starts from the safe one. */}
          <Button size="xs" variant="default" autoFocus onClick={() => setAsking(false)}>
            {cancel}
          </Button>
        </Group>
      </Stack>
    </Alert>
  );
}
