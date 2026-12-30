import { Alert, Button, Group, Input, Stack, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { useDidUpdate } from "@mantine/hooks";
import { type Ref, useRef, useState } from "react";
import { ErrorText, Message, useMessages } from "../../i18n";
import { AmountInput } from "../AmountInput";
import { CategoryPicker } from "../categories/CategoryPicker";
import { placeError } from "../formErrors";
import { readAmount } from "../uploads/money";
import {
  type Purchase,
  useAddPurchase,
  useCreateReimbursement,
  useUpdatePurchase,
} from "./queries";

interface PurchaseFormProps {
  /** The Reimbursement it is in, or null while there is none: the first purchase creates it. */
  reimbursementId: string | null;
  /** The transfers of the Reimbursement, or those a new one is made of. */
  transferIds: string[];
  /** The purchase being edited, or null to add one. */
  purchase: Purchase | null;
  /** The day of one that is given no other: `2026-02-03`. */
  day: string;
  onSaved: () => void;
  /** Without it there is nothing to go back to. */
  onCancel?: () => void;
  /** Its first field. */
  ref?: Ref<HTMLInputElement>;
}

/** A purchase is a cost, never below zero. */
const POSITIVE = { allowNegative: false };

/** Adds a purchase that a transfer paid for, or corrects one. */
export function PurchaseForm({
  reimbursementId,
  transferIds,
  purchase,
  day,
  onSaved,
  onCancel,
  ref,
}: PurchaseFormProps) {
  const { cancel, split: text } = useMessages();
  const dayField = useRef<HTMLInputElement>(null);
  const form = useForm({
    initialValues: {
      // Text, as typed: money never passes through a float.
      amount: purchase?.amount ?? "",
      category_id: purchase?.category_id ?? null,
      // Null until it is touched: the day of the transfers, which moves when
      // an earlier one joins them.
      date: purchase?.date ?? (null as string | null),
      merchant: purchase?.merchant ?? "",
      description: purchase?.description ?? "",
    },
    // Only what is missing. The rest are the backend's rules, and its messages
    // come back beside the fields.
    validate: {
      amount: (value) =>
        readAmount(value, POSITIVE) === null ? <Message of={(m) => m.split.amountMissing} /> : null,
      category_id: (value) =>
        value === null ? <Message of={(m) => m.split.categoryMissing} /> : null,
      // Typed in part it reads as empty, and would be taken for the default.
      date: () =>
        dayField.current?.validity.badInput ? <Message of={(m) => m.split.dayIncomplete} /> : null,
    },
  });
  const [formError, setFormError] = useState<Error | null>(null);
  // A purchase refused as too large may fit once another transfer has joined.
  useDidUpdate(() => {
    form.clearErrors();
    setFormError(null);
  }, [transferIds.length]);
  const create = useCreateReimbursement();
  const add = useAddPurchase();
  const update = useUpdatePurchase();

  function submit({ category_id, ...values }: typeof form.values) {
    const amount = readAmount(values.amount, POSITIVE);
    if (category_id === null || amount === null) {
      return; // Refused by `validate` already.
    }
    setFormError(null);
    const body = {
      amount,
      category_id,
      // Emptied, it is the day of the transfer again.
      date: values.date || day,
      merchant: values.merchant.trim() || null,
      description: values.description.trim() || null,
    };
    const callbacks = {
      onSuccess: onSaved,
      onError: (error: Error) => {
        const { byField, alert } = placeError(
          error,
          ["amount", "category_id", "date", "merchant", "description"],
          {
            reimbursement_purchases_exceed_transfers: "amount",
            category_archived: "category_id",
            transaction_category_not_found: "category_id",
          },
        );
        form.setErrors(byField);
        setFormError(alert);
      },
    };
    if (reimbursementId === null) {
      create.mutate({ transfer_ids: transferIds, purchases: [body] }, callbacks);
    } else if (purchase === null) {
      add.mutate({ reimbursementId, ...body }, callbacks);
    } else {
      update.mutate({ reimbursementId, id: purchase.id, ...body }, callbacks);
    }
  }

  return (
    <form noValidate onSubmit={form.onSubmit(submit)}>
      <Stack gap="sm">
        {formError && (
          <Alert color="red" title={text.saveFailed}>
            <ErrorText of={formError} />
          </Alert>
        )}
        <AmountInput
          ref={ref}
          label={text.amount}
          withAsterisk
          autoFocus
          {...POSITIVE}
          {...form.getInputProps("amount")}
          value={form.values.amount}
        />
        <Input.Wrapper
          label={text.category}
          labelElement="div"
          withAsterisk
          error={form.errors.category_id}
          // It chooses in the list. After a misspelt name there is nothing to
          // choose, and it would send the form with the Category chosen before.
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
            }
          }}
        >
          <CategoryPicker
            label={text.category}
            value={form.values.category_id}
            onChange={(id) => form.setFieldValue("category_id", id)}
          />
        </Input.Wrapper>
        <TextInput
          ref={dayField}
          type="date"
          label={text.day}
          description={text.dayHint(transferIds.length > 1)}
          {...form.getInputProps("date")}
          value={form.values.date ?? day}
        />
        <TextInput label={text.merchant} {...form.getInputProps("merchant")} />
        <TextInput label={text.description} {...form.getInputProps("description")} />
        <Group>
          <Button type="submit" loading={create.isPending || add.isPending || update.isPending}>
            {purchase ? text.save : text.add}
          </Button>
          {onCancel && (
            <Button variant="default" onClick={onCancel}>
              {cancel}
            </Button>
          )}
        </Group>
      </Stack>
    </form>
  );
}
