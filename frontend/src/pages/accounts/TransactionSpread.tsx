import { Anchor, Button, Group, NativeSelect, NumberInput, Stack, Text } from "@mantine/core";
import { type FormEvent, type KeyboardEvent, useRef, useState } from "react";
import type { Schemas } from "../../api";
import { ErrorText, useFormat, useMessages } from "../../i18n";
import { addMonths } from "./months";
import { useUpdateTransaction } from "./queries";
import { hasFocus, useRowForm } from "./rowForm";

type Transaction = Schemas["TransactionResponse"];
type Spread = Schemas["SpreadResponse"];

/** The backend's limits, told before it has to refuse. */
const MIN_MONTHS = 2;
const MAX_MONTHS = 60;

/** How far from the month of payment the first month is offered, each way. */
const OFFERED_AROUND = 24;

const FULL_WIDTH = { width: "100%" };

/**
 * The months a payment covers (GLOSSARY: Spread Payment): read in its row, set
 * and taken back there. For one that `canBeSpread`.
 */
export function TransactionSpread({ transaction }: { transaction: Transaction }) {
  const { transactionSpread: text } = useMessages();
  const format = useFormat();
  const form = useRowForm();
  const { spread } = transaction;

  if (form.isOpen) {
    return <SpreadForm transaction={transaction} onClose={form.close} />;
  }
  return (
    <Text size="sm">
      {spread !== null && <>{text.covers(format.months(spread.first_month, lastMonth(spread)))} </>}
      <Anchor
        component="button"
        type="button"
        size="xs"
        c="dimmed"
        autoFocus={form.takesFocus}
        onClick={form.open}
      >
        {spread === null ? text.add : text.edit}
      </Anchor>
    </Text>
  );
}

function lastMonth({ first_month, months }: Spread): string {
  return addMonths(first_month, months - 1);
}

interface SpreadFormProps {
  transaction: Transaction;
  /** `hadFocus` is false when the User is elsewhere on the page by now. */
  onClose: (hadFocus: boolean) => void;
}

function SpreadForm({ transaction, onClose }: SpreadFormProps) {
  const { transactionSpread: text, cancel } = useMessages();
  const format = useFormat();
  const { spread } = transaction;
  const isFiled = transaction.category_id !== null;
  // Not when the Category is chosen with this open: by then the User is in another row.
  const [openedFiled] = useState(isFiled);
  const paidIn = addMonths(transaction.start_date, 0);
  const [months, setMonths] = useState<string | number>(spread?.months ?? 12);
  const [firstMonth, setFirstMonth] = useState(spread?.first_month ?? paidIn);
  const field = useRef<HTMLInputElement>(null);
  const save = useUpdateTransaction(transaction.id);

  const isInLimits = typeof months === "number" && months >= MIN_MONTHS && months <= MAX_MONTHS;

  function send(changed: Schemas["SpreadUpdate"] | null) {
    const form = field.current?.form;
    save.mutate({ spread: changed }, { onSuccess: () => onClose(hasFocus(form)) });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (isInLimits) {
      send({ months, first_month: firstMonth });
    } else {
      field.current?.focus();
    }
  }

  function closeOnEscape(event: KeyboardEvent) {
    if (event.key === "Escape") {
      onClose(true);
    }
  }

  if (!isFiled) {
    return (
      <Group gap="xs" my={4} style={FULL_WIDTH} onKeyDown={closeOnEscape}>
        <Text size="sm">{text.needsCategory}</Text>
        <Button size="compact-sm" variant="default" autoFocus onClick={() => onClose(true)}>
          {cancel}
        </Button>
      </Group>
    );
  }
  return (
    <form noValidate onSubmit={submit} onKeyDown={closeOnEscape} style={FULL_WIDTH}>
      <Stack gap="xs" my={4}>
        <Group gap="xs" align="flex-start">
          <NumberInput
            ref={field}
            label={text.months}
            w={150}
            autoFocus={openedFiled}
            allowDecimal={false}
            allowNegative={false}
            // Refused in words below: put right silently, 120 would become 60.
            clampBehavior="none"
            min={MIN_MONTHS}
            max={MAX_MONTHS}
            value={months}
            onChange={setMonths}
            error={!isInLimits && text.limits(MIN_MONTHS, MAX_MONTHS)}
          />
          <NativeSelect
            label={text.firstMonth}
            w={200}
            value={firstMonth}
            onChange={(event) => setFirstMonth(event.currentTarget.value)}
            data={offered(paidIn, spread?.first_month).map((month) => ({
              value: month,
              label: format.month(month),
            }))}
          />
        </Group>
        {isInLimits && (
          <Text size="xs" c="dimmed">
            {text.covers(format.months(firstMonth, lastMonth({ months, first_month: firstMonth })))}
          </Text>
        )}
        {save.error && (
          <Text size="sm" c="red" role="alert">
            <ErrorText of={save.error} />
          </Text>
        )}
        <Group gap="xs">
          <Button type="submit" size="compact-sm" loading={save.isPending}>
            {text.save}
          </Button>
          {spread !== null && (
            <Button
              size="compact-sm"
              variant="light"
              color="red"
              disabled={save.isPending}
              onClick={() => send(null)}
            >
              {text.remove}
            </Button>
          )}
          <Button size="compact-sm" variant="default" onClick={() => onClose(true)}>
            {cancel}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

/** The months to choose the first one from; the one already saved wherever it is. */
function offered(paidIn: string, saved: string | undefined): string[] {
  const around = Array.from({ length: 2 * OFFERED_AROUND + 1 }, (_, index) =>
    addMonths(paidIn, index - OFFERED_AROUND),
  );
  return saved === undefined || around.includes(saved) ? around : [...around, saved].sort();
}
