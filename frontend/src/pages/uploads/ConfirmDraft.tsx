import { Alert, Button, Group, Stack, Text, Title } from "@mantine/core";
import { type FormEvent, useState } from "react";
import { ErrorText, useFormat, useMessages } from "../../i18n";
import { AmountInput } from "../AmountInput";
import type { Account } from "../accounts/queries";
import { placeError } from "../formErrors";
import { Figure } from "./Figure";
import { readAmount, subtract } from "./money";
import {
  type Batch,
  type MissingPayment,
  type Reconciliation,
  useConfirmDraft,
  useMissingPayments,
} from "./queries";

interface ConfirmDraftProps {
  batch: Batch;
  account: Account;
  onConfirmed: (record: Reconciliation) => void;
}

/**
 * Asks whether the banking app shows the Available Balance, and confirms the
 * Draft with the answer. The figure sent is always the one the User compared:
 * if the Draft has changed since, the difference is recorded, and what follows
 * (`StatementSaved`) tells it.
 */
export function ConfirmDraft({ batch, account, onConfirmed }: ConfirmDraftProps) {
  const { draft: text } = useMessages();
  const format = useFormat();
  const confirm = useConfirmDraft();
  const [differs, setDiffers] = useState(false);
  // Text, as typed: money never passes through a float.
  const [figure, setFigure] = useState("");
  const [missing, setMissing] = useState(false);
  const amount = readAmount(figure);

  const { booked, available } = batch.balance;
  const unanswered = useMissingPayments(batch.batch_id).data ?? [];
  const culprit = amount && explains(unanswered, subtract(available, amount));
  const pending = subtract(available, booked);
  const { byField, alert } = confirm.error
    ? placeError(confirm.error, differs ? ["available_balance"] : [])
    : { byField: {}, alert: null };

  function forgetAnswer() {
    setMissing(false);
    confirm.reset();
  }

  function send(availableBalance: string) {
    confirm.mutate(
      { id: batch.batch_id, available_balance: availableBalance },
      { onSuccess: onConfirmed },
    );
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (amount === null) {
      setMissing(true);
    } else {
      send(amount);
    }
  }

  return (
    <Stack gap="sm">
      <Title order={3}>{text.question(format.money(available, account.currency))}</Title>
      {pending !== "0.00" && (
        // The Balance above leaves these out: without this line the two
        // figures look like a mistake.
        <Text>
          {text.settledAndPending(
            format.money(booked, account.currency),
            format.money(pending, account.currency),
          )}
        </Text>
      )}
      <Text size="sm" c="dimmed">
        {text.confirmFinal}
      </Text>
      {alert && (
        <Alert color="red" title={text.confirmFailed}>
          <ErrorText of={alert} />
        </Alert>
      )}
      {differs ? (
        <form noValidate onSubmit={submit}>
          <Stack gap="sm">
            <AmountInput
              label={text.appFigure}
              withAsterisk
              autoFocus
              maw={320}
              value={figure}
              onChange={(value) => {
                setFigure(value);
                forgetAnswer();
              }}
              error={missing ? text.appFigureMissing : byField.available_balance}
            />
            {amount !== null && (
              <div>
                <Figure
                  label={text.difference}
                  value={format.difference(subtract(available, amount), account.currency)}
                  color={subtract(available, amount) === "0.00" ? "green" : "red"}
                />
                <Text size="sm" c="dimmed">
                  {text.differenceWhy}
                </Text>
                {culprit && (
                  <Text size="sm" mt="xs">
                    {text.differenceIs(culprit.merchant ?? "")}
                  </Text>
                )}
              </div>
            )}
            <Group>
              <Button type="submit" loading={confirm.isPending}>
                {text.confirmFigure}
              </Button>
              <Button
                variant="default"
                disabled={confirm.isPending}
                onClick={() => {
                  setDiffers(false);
                  forgetAnswer();
                }}
              >
                {text.back}
              </Button>
            </Group>
          </Stack>
        </form>
      ) : (
        <Group>
          <Button loading={confirm.isPending} onClick={() => send(available)}>
            {text.yes}
          </Button>
          <Button
            variant="default"
            disabled={confirm.isPending}
            onClick={() => {
              setDiffers(true);
              forgetAnswer();
            }}
          >
            {text.no}
          </Button>
        </Group>
      )}
    </Stack>
  );
}

/** The payment still counted as pending that is the whole of a difference. */
function explains(missing: MissingPayment[], difference: string) {
  return missing.find(
    ({ answer, transaction }) =>
      answer === "still_pending" && subtract(transaction.amount, transaction.fee) === difference,
  )?.transaction;
}
