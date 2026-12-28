import {
  Alert,
  Button,
  Group,
  NumberInput,
  Select,
  Stack,
  Switch,
  TagsInput,
  Text,
  TextInput,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { type ReactNode, useState } from "react";
import type { Schemas } from "../../api";
import { placeError } from "../formErrors";
import { type Account, type Institution, useCreateAccount, useUpdateAccount } from "./queries";

type Currency = Schemas["Currency"];

interface AccountValues {
  name: string;
  institution: Institution["institution"] | null;
  product: string | null;
  currency: Currency | null;
  aliases: string[];
  hasOpeningBalance: boolean;
  opening_balance: number | string;
  opening_balance_date: string;
}

const EDITABLE = ["name", "aliases"] as const;
const FIELDS = [
  ...EDITABLE,
  "institution",
  "product",
  "currency",
  "opening_balance",
  "opening_balance_date",
] as const;

const FIXED = "Cannot be changed later.";

/** A bank's `alias_pattern`, filled in. */
function fillPattern(pattern: string, currency: string, name: string): string {
  // Functions, so that a `$&` in a name stays what the User typed.
  return pattern.replace("{currency}", () => currency).replace("{name}", () => name);
}

/** One line of a field's description. A span: the description is a `<p>`, which holds no list. */
function Example({ children }: { children: ReactNode }) {
  return (
    <Text span inherit display="block" my={4}>
      • {children}
    </Text>
  );
}

interface AccountFormProps {
  /** The Account being edited, or null to add one. */
  account: Account | null;
  accounts: Account[];
  institutions: Institution[];
  onSaved: () => void;
  onCancel: () => void;
}

/** Adds an Account, or edits what can be changed on one. */
export function AccountForm({
  account,
  accounts,
  institutions,
  onSaved,
  onCancel,
}: AccountFormProps) {
  const form = useForm<AccountValues>({
    initialValues: {
      name: account?.name ?? "",
      institution: account?.institution ?? null,
      product: account?.product ?? null,
      // Never preselected: a wrong one is easy to save by not looking.
      currency: account?.currency ?? null,
      aliases: account?.aliases ?? [],
      hasOpeningBalance: false,
      opening_balance: "",
      opening_balance_date: "",
    },
    // Only what is missing. Lengths and bounds are the backend's rules, and
    // its messages come back beside the fields.
    validate: {
      name: (value) => (value === "" ? "Enter a name" : null),
      institution: (value) => (value === null ? "Pick a bank" : null),
      product: (value) => (value === null ? "Pick a product" : null),
      currency: (value) => (value === null ? "Pick a currency" : null),
      opening_balance: (value, { hasOpeningBalance }) =>
        hasOpeningBalance && value === "" ? "Enter the balance" : null,
      opening_balance_date: (value, { hasOpeningBalance }) =>
        hasOpeningBalance && value === "" ? "Enter the date" : null,
    },
  });
  const [formError, setFormError] = useState<string | null>(null);
  const create = useCreateAccount();
  const update = useUpdateAccount();

  const { values } = form;
  const name = values.name.trim();
  const bank = institutions.find((each) => each.institution === values.institution);
  const product = bank?.products.find((each) => each.name === values.product);
  const bankPattern = bank?.products.find((each) => each.alias_pattern !== null)?.alias_pattern;

  const nameTaken = accounts.some(
    (each) =>
      each.is_active &&
      each.id !== account?.id &&
      each.name.trim().toLowerCase() === name.toLowerCase(),
  );
  const suggestion =
    product?.alias_pattern && name !== "" && values.currency !== null
      ? fillPattern(product.alias_pattern, values.currency, name)
      : null;

  function submit({ institution, product, currency, ...rest }: AccountValues) {
    setFormError(null);
    // Per call, not on the hook: a panel already closed must not close the
    // next one when its answer arrives.
    const callbacks = {
      onSuccess: onSaved,
      onError: (error: Error) => {
        const { byField, alert } = placeError(error, account ? EDITABLE : FIELDS, {
          account_product_unknown: "product",
        });
        form.setErrors(byField);
        setFormError(alert);
      },
    };
    if (account) {
      update.mutate({ id: account.id, name: rest.name, aliases: rest.aliases }, callbacks);
      return;
    }
    if (institution === null || product === null || currency === null) {
      return; // `validate` has already said so beside the field.
    }
    create.mutate(
      {
        name: rest.name,
        aliases: rest.aliases,
        institution,
        product,
        currency,
        ...(rest.hasOpeningBalance && {
          // Text, not a float: the backend reads money as a decimal.
          opening_balance: String(rest.opening_balance),
          // The native input's own YYYY-MM-DD, never a Date: no time zone.
          opening_balance_date: rest.opening_balance_date,
        }),
      },
      callbacks,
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
          disabled={account !== null}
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
          disabled={account !== null || !bank}
          data={bank?.products.map((each) => each.name) ?? []}
          {...form.getInputProps("product")}
        />
        <Select
          label="Currency"
          description={FIXED}
          placeholder={bank ? "Pick a currency" : "Pick a bank first"}
          withAsterisk
          allowDeselect={false}
          disabled={account !== null || !bank}
          data={bank?.currencies ?? []}
          {...form.getInputProps("currency")}
        />
        <TagsInput
          label="Aliases"
          description={
            <>
              How statements of your other accounts name this one. A transfer that mentions an alias
              counts as moving your own money, not as spending. Press Enter after each. Optional.
              {bank && bankPattern && (
                <Example>
                  A pocket: its name in the app, written the way {bank.name} does, such as “
                  {fillPattern(bankPattern, "GBP", "Savings")}”.
                </Example>
              )}
              <Example>
                A personal account: its owner’s name as the bank has it, such as “Alex Example”.
              </Example>
              <Example>
                A joint account: copy its label from a statement that shows a transfer to it.
              </Example>
              An alias affects later uploads only: add it before you upload a statement.
            </>
          }
          // Enter ends an alias, a comma does not: a bank's label may hold one.
          splitChars={[]}
          {...form.getInputProps("aliases")}
        />
        {suggestion && !values.aliases.includes(suggestion) && (
          <Group gap="xs">
            <Text size="sm">{bank?.name} probably calls it</Text>
            <Button
              size="compact-sm"
              variant="light"
              onClick={() => form.setFieldValue("aliases", [...values.aliases, suggestion])}
            >
              Add “{suggestion}”
            </Button>
          </Group>
        )}
        {account === null && (
          <Switch
            label="My statement does not start from the day the account was opened"
            {...form.getInputProps("hasOpeningBalance", { type: "checkbox" })}
          />
        )}
        {values.hasOpeningBalance && (
          <>
            <NumberInput
              label="Opening balance"
              description="The balance just before the first row of your statement. Below zero if the account was overdrawn."
              withAsterisk
              hideControls
              decimalScale={2}
              {...form.getInputProps("opening_balance")}
            />
            <TextInput
              type="date"
              label="Opening balance date"
              description="The date of that first row."
              withAsterisk
              {...form.getInputProps("opening_balance_date")}
            />
          </>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {account ? "Save" : "Add account"}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
