import { Alert, Button, Group, NumberInput, Stack, Text, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import type { Schemas } from "../../api";
import { ErrorText, Message, useFormat, useMessages } from "../../i18n";
import type { Account } from "../accounts/queries";
import { placeError } from "../formErrors";
import { Figure } from "./Figure";
import { isAmount, subtract } from "./money";
import { type Batch, useConfirmDraft } from "./queries";

interface ConfirmDraftProps {
  batch: Batch;
  account: Account;
}

/**
 * Asks whether the banking app shows the Available Balance, and confirms the
 * Draft with the answer. The figure sent is always the one the User compared:
 * if the Draft has changed since, the difference is recorded, and the notice
 * afterwards tells it.
 */
export function ConfirmDraft({ batch, account }: ConfirmDraftProps) {
  const { draft: text } = useMessages();
  const format = useFormat();
  const navigate = useNavigate();
  const confirm = useConfirmDraft();
  const [differs, setDiffers] = useState(false);
  // Text, as typed: money never passes through a float.
  const [figure, setFigure] = useState("");
  const [missing, setMissing] = useState(false);

  const { booked, available } = batch.balance;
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
      {
        onSuccess: (record) => {
          notifications.show({
            color: "green",
            title: <Message of={(m) => m.draft.confirmedNotice} />,
            message: <Outcome record={record} account={account} />,
          });
          navigate("/accounts");
        },
      },
    );
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (isAmount(figure)) {
      send(figure);
    } else {
      setMissing(true);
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
            <NumberInput
              label={text.appFigure}
              withAsterisk
              autoFocus
              hideControls
              withKeyboardEvents={false}
              decimalScale={2}
              maw={320}
              value={figure}
              onValueChange={({ value }) => {
                setFigure(value);
                forgetAnswer();
              }}
              error={missing ? text.appFigureMissing : byField.available_balance}
            />
            {isAmount(figure) && (
              <div>
                <Figure
                  label={text.difference}
                  value={format.difference(subtract(available, figure), account.currency)}
                  color={subtract(available, figure) === "0.00" ? "green" : "red"}
                />
                <Text size="sm" c="dimmed">
                  {text.differenceWhy}
                </Text>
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

interface OutcomeProps {
  record: Schemas["ReconciliationResponse"];
  account: Account;
}

/** What the Reconciliation recorded, for the notice that outlives the page. */
function Outcome({ record, account }: OutcomeProps) {
  const { draft: text } = useMessages();
  const format = useFormat();
  const difference = record.available_difference;
  return (
    <Text span inherit style={{ overflowWrap: "anywhere" }}>
      {text.confirmedBalance(
        account.name,
        format.money(record.computed_available, account.currency),
      )}
      {Number(difference) !== 0 &&
        ` ${text.differenceRecorded(format.difference(difference, account.currency))}`}
    </Text>
  );
}
