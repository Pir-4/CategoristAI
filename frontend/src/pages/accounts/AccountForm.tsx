import { Alert, Button, Group, Select, Stack, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { useState } from "react";
import type { Schemas } from "../../api";
import { placeError } from "../formErrors";
import { type Account, type Institution, useCreateAccount } from "./queries";

type Currency = Schemas["Currency"];

interface AccountValues {
  name: string;
  institution: Institution["institution"] | null;
  product: string | null;
  currency: Currency | null;
}

const FIELDS = ["name", "institution", "product", "currency"] as const;

const FIXED = "Cannot be changed later.";

interface AccountFormProps {
  accounts: Account[];
  institutions: Institution[];
  onSaved: () => void;
  onCancel: () => void;
}

/** Adds an Account. */
export function AccountForm({ accounts, institutions, onSaved, onCancel }: AccountFormProps) {
  const form = useForm<AccountValues>({
    initialValues: {
      name: "",
      institution: null,
      product: null,
      // Never preselected: a wrong one is easy to save by not looking.
      currency: null,
    },
    // Only what is missing. Lengths and bounds are the backend's rules, and
    // its messages come back beside the fields.
    validate: {
      name: (value) => (value === "" ? "Enter a name" : null),
      institution: (value) => (value === null ? "Pick a bank" : null),
      product: (value) => (value === null ? "Pick a product" : null),
      currency: (value) => (value === null ? "Pick a currency" : null),
    },
  });
  const [formError, setFormError] = useState<string | null>(null);
  const create = useCreateAccount();

  const { values } = form;
  const name = values.name.trim();
  const bank = institutions.find((each) => each.institution === values.institution);

  const nameTaken = accounts.some(
    (each) => each.is_active && each.name.trim().toLowerCase() === name.toLowerCase(),
  );

  function submit({ institution, product, currency, name }: AccountValues) {
    setFormError(null);
    if (institution === null || product === null || currency === null) {
      return; // `validate` has already said so beside the field.
    }
    create.mutate(
      {
        name,
        institution,
        product,
        currency,
      },
      // Per call, not on the hook: a panel already closed must not close the
      // next one when its answer arrives.
      {
        onSuccess: onSaved,
        onError: (error) => {
          const { byField, alert } = placeError(error, FIELDS, {
            account_product_unknown: "product",
          });
          form.setErrors(byField);
          setFormError(alert);
        },
      },
    );
  }

  return (
    <form noValidate onSubmit={form.onSubmit(submit, () => setFormError(null))}>
      <Stack>
        {formError && (
          <Alert color="red" title="Could not save the account">
            {formError}
          </Alert>
        )}
        <TextInput
          label="Name"
          description="Your own label. You can change it at any time."
          withAsterisk
          data-autofocus
          {...form.getInputProps("name")}
        />
        {nameTaken && (
          <Alert color="yellow">
            You already have an open account called “{name}”. You can still save this one.
          </Alert>
        )}
        <Select
          label="Bank"
          description={FIXED}
          placeholder="Pick a bank"
          withAsterisk
          allowDeselect={false}
          data={institutions.map((each) => ({ value: each.institution, label: each.name }))}
          {...form.getInputProps("institution")}
          onChange={(value) => {
            // What one bank offers says nothing about the next.
            form.setValues({ institution: value, product: null, currency: null });
          }}
        />
        <Select
          label="Product"
          description={`What the bank calls this kind of account. ${FIXED}`}
          placeholder={bank ? "Pick a product" : "Pick a bank first"}
          withAsterisk
          allowDeselect={false}
          disabled={!bank}
          data={bank?.products.map((each) => each.name) ?? []}
          {...form.getInputProps("product")}
        />
        <Select
          label="Currency"
          description={FIXED}
          placeholder={bank ? "Pick a currency" : "Pick a bank first"}
          withAsterisk
          allowDeselect={false}
          disabled={!bank}
          data={bank?.currencies ?? []}
          {...form.getInputProps("currency")}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" loading={create.isPending}>
            Add account
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
