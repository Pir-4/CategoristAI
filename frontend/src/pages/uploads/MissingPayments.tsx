import { Alert, Paper, Radio, Select, Stack, Text, Title } from "@mantine/core";
import { useState } from "react";
import { ErrorText, useFormat, useMessages } from "../../i18n";
import type { Account } from "../accounts/queries";
import { LoadFailed } from "../LoadFailed";
import {
  type Batch,
  type MissingPayment,
  useAnswerMissingPayment,
  useMissingPayments,
} from "./queries";

interface MissingPaymentsProps {
  batch: Batch;
  currency: Account["currency"];
}

/**
 * The pending payments the Draft's file should have and does not: the bank
 * cancelled each, booked it as something else, or is still to book it, and
 * only the User can tell. Nothing here has to be answered before confirming.
 */
export function MissingPayments({ batch, currency }: MissingPaymentsProps) {
  const { missingPayments: text } = useMessages();
  const missing = useMissingPayments(batch.batch_id);
  if (missing.data === undefined) {
    return (
      missing.error && (
        <LoadFailed
          title={text.loadFailed}
          error={missing.error}
          retrying={missing.isFetching}
          onRetry={() => missing.refetch()}
        />
      )
    );
  }
  if (missing.data.length === 0) {
    return null;
  }
  return (
    <Stack gap="sm">
      <Title order={3}>{text.title}</Title>
      <Text>{text.why}</Text>
      {missing.data.map((each) => (
        <Question
          key={each.transaction.id}
          batchId={batch.batch_id}
          payment={each}
          currency={currency}
        />
      ))}
    </Stack>
  );
}

interface QuestionProps {
  batchId: string;
  payment: MissingPayment;
  currency: Account["currency"];
}

function Question({ batchId, payment, currency }: QuestionProps) {
  const { missingPayments: text } = useMessages();
  const format = useFormat();
  const write = useAnswerMissingPayment(batchId);
  // "The same as" is an answer only with the Transaction it is.
  const [choosing, setChoosing] = useState(false);
  const { transaction, candidates } = payment;
  const kept = write.isPending ? write.variables : payment;
  const answer = choosing ? "same_payment" : kept.answer;

  function pick(value: string) {
    write.reset();
    setChoosing(value === "same_payment");
    if (value === "still_pending" || value === "cancelled") {
      write.mutate({ paymentId: transaction.id, answer: value });
    }
  }

  return (
    <Paper withBorder p="md">
      <Radio.Group
        label={text.which(
          transaction.merchant ?? "",
          format.money(transaction.amount, currency),
          format.day(transaction.start_date),
        )}
        value={answer}
        onChange={pick}
      >
        <Stack gap="sm" mt="sm">
          <Radio
            value="same_payment"
            label={text.same}
            description={candidates.length === 0 ? text.noCandidates : text.sameWhy}
            disabled={write.isPending || candidates.length === 0}
          />
          {answer === "same_payment" && (
            <Select
              label={text.choose}
              placeholder={text.choosePlaceholder}
              pl="xl"
              maw={560}
              allowDeselect={false}
              disabled={write.isPending}
              data={candidates.map((each) => ({
                value: each.id,
                label: [
                  format.day(each.start_date),
                  each.merchant,
                  format.money(each.amount, currency),
                ].join(" · "),
              }))}
              value={choosing ? null : (kept.same_as_id ?? null)}
              onChange={(id) => {
                if (id !== null) {
                  setChoosing(false);
                  write.mutate({
                    paymentId: transaction.id,
                    answer: "same_payment",
                    same_as_id: id,
                  });
                }
              }}
            />
          )}
          <Radio
            value="cancelled"
            label={text.cancelled}
            description={text.cancelledWhy}
            disabled={write.isPending}
          />
          <Radio
            value="still_pending"
            label={text.stillPending}
            description={text.stillPendingWhy}
            disabled={write.isPending}
          />
        </Stack>
      </Radio.Group>
      {write.error && (
        <Alert color="red" mt="sm" title={text.notSaved}>
          <ErrorText of={write.error} />
        </Alert>
      )}
    </Paper>
  );
}
