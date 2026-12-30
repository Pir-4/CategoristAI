import {
  Alert,
  Button,
  Group,
  Input,
  Select,
  Stack,
  Switch,
  TagsInput,
  Text,
  TextInput,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { type ReactNode, useRef, useState } from "react";
import { fieldErrors, type Schemas } from "../../api";
import { ErrorText, Message, useMessages } from "../../i18n";
import { AmountInput } from "../AmountInput";
import { placeError } from "../formErrors";
import { readAmount } from "../uploads/money";
import { AliasEffect } from "./AliasEffect";
import { AliasOffers } from "./AliasOffers";
import { type Account, type Institution, useCreateAccount, useUpdateAccount } from "./queries";
import { useAliasChange } from "./useAliasChange";

type Currency = Schemas["Currency"];

interface AccountValues {
  name: string;
  institution: Institution["institution"] | null;
  product: string | null;
  currency: Currency | null;
  aliases: string[];
  /** Empty where the Account is filed from its beginning. */
  filing_start: string;
  hasOpeningBalance: boolean;
  /** As typed: `readAmount` says what it amounts to. */
  opening_balance: string;
  opening_balance_date: string;
}

const EDITABLE = ["name", "aliases", "filing_start"] as const;
const FIELDS = [
  ...EDITABLE,
  "institution",
  "product",
  "currency",
  "opening_balance",
  "opening_balance_date",
] as const;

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
  const { cancel, accounts: labels, accountForm: text } = useMessages();
  const filingStart = useRef<HTMLInputElement>(null);
  const form = useForm<AccountValues>({
    initialValues: {
      name: account?.name ?? "",
      institution: account?.institution ?? null,
      product: account?.product ?? null,
      // Never preselected: a wrong one is easy to save by not looking.
      currency: account?.currency ?? null,
      aliases: account?.aliases ?? [],
      filing_start: account?.filing_start ?? "",
      hasOpeningBalance: false,
      opening_balance: "",
      opening_balance_date: "",
    },
    // Only what is missing. Lengths and bounds are the backend's rules, and
    // its messages come back beside the fields.
    validate: {
      name: (value) => (value === "" ? <Message of={(m) => m.accountForm.nameMissing} /> : null),
      institution: (value) =>
        value === null ? <Message of={(m) => m.accountForm.bankMissing} /> : null,
      product: (value) =>
        value === null ? <Message of={(m) => m.accountForm.productMissing} /> : null,
      currency: (value) =>
        value === null ? <Message of={(m) => m.accountForm.currencyMissing} /> : null,
      // Half a date reads as an empty field: saved, it would take the day away.
      filing_start: () =>
        filingStart.current?.validity.badInput ? (
          <Message of={(m) => m.accountForm.filingStartIncomplete} />
        ) : null,
      opening_balance: (value, { hasOpeningBalance }) =>
        hasOpeningBalance && readAmount(value) === null ? (
          <Message of={(m) => m.accountForm.openingBalanceMissing} />
        ) : null,
      opening_balance_date: (value, { hasOpeningBalance }) =>
        hasOpeningBalance && value === "" ? (
          <Message of={(m) => m.accountForm.openingDateMissing} />
        ) : null,
    },
  });
  const [formError, setFormError] = useState<Error | null>(null);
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
  const guess =
    bank && product?.alias_pattern && name !== "" && values.currency !== null
      ? { bank: bank.name, alias: fillPattern(product.alias_pattern, values.currency, name) }
      : null;

  const aliasChange = useAliasChange(account, values.aliases);
  const aliasRefused = fieldErrors(aliasChange.error).aliases;

  function submit({ institution, product, currency, ...rest }: AccountValues) {
    // A click on Save takes in a name still being typed: what it does has to
    // be shown first.
    if (aliasChange.unseen) {
      return;
    }
    setFormError(null);
    const agreement = aliasChange.agree();
    if (agreement === null) {
      return;
    }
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
        aliasChange.refused(error);
      },
    };
    if (account) {
      update.mutate(
        {
          id: account.id,
          // Left out, the Account keeps what it has. What this form was opened
          // with may be old by now: sent back, it would undo a change made in
          // another tab since, such as an Alias added there.
          ...(form.isDirty("name") && { name: rest.name }),
          ...(aliasChange.changed && { aliases: rest.aliases, ...agreement }),
          // Null, and not left out, is what takes the day away.
          ...(form.isDirty("filing_start") && { filing_start: rest.filing_start || null }),
        },
        callbacks,
      );
      return;
    }
    if (institution === null || product === null || currency === null) {
      return; // `validate` has already said so beside the field.
    }
    create.mutate(
      {
        name: rest.name,
        aliases: rest.aliases,
        ...agreement,
        institution,
        product,
        currency,
        filing_start: rest.filing_start || null,
        ...(rest.hasOpeningBalance && {
          // Text, not a float: the backend reads money as a decimal.
          opening_balance: readAmount(rest.opening_balance),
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
          <Alert color="red" title={text.saveFailed}>
            <ErrorText of={formError} />
          </Alert>
        )}
        <TextInput
          label={labels.name}
          description={text.nameHint}
          withAsterisk
          data-autofocus
          {...form.getInputProps("name")}
        />
        {nameTaken && <Alert color="yellow">{text.nameTaken(name)}</Alert>}
        <Select
          label={labels.bank}
          description={text.fixed}
          placeholder={text.bankMissing}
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
          label={labels.product}
          description={`${text.productHint} ${text.fixed}`}
          placeholder={bank ? text.productMissing : text.bankFirst}
          withAsterisk
          allowDeselect={false}
          disabled={account !== null || !bank}
          data={bank?.products.map((each) => each.name) ?? []}
          {...form.getInputProps("product")}
        />
        <Select
          label={labels.currency}
          description={text.fixed}
          placeholder={bank ? text.currencyMissing : text.bankFirst}
          withAsterisk
          allowDeselect={false}
          disabled={account !== null || !bank}
          data={bank?.currencies ?? []}
          {...form.getInputProps("currency")}
        />
        <TextInput
          ref={filingStart}
          type="date"
          label={text.filingStart}
          description={text.filingStartHint}
          rightSection={
            (values.filing_start !== "" || form.errors.filing_start) && (
              <Input.ClearButton
                aria-label={text.filingStartClear}
                onClick={() => {
                  if (filingStart.current) {
                    // Half a date is the browser's own, not in the form's values.
                    filingStart.current.value = "";
                    filingStart.current.focus();
                  }
                  form.setFieldValue("filing_start", "");
                }}
              />
            )
          }
          {...form.getInputProps("filing_start")}
        />
        <TagsInput
          label={text.aliases}
          description={
            <>
              {text.aliasesHint}
              {bank && bankPattern && (
                <Example>
                  {text.pocketExample(bank.name, fillPattern(bankPattern, "GBP", "Savings"))}
                </Example>
              )}
              <Example>{text.personalExample}</Example>
              <Example>{text.jointExample}</Example>
              {text.aliasesSaved}
            </>
          }
          // Enter ends an alias, a comma does not: a bank's label may hold one.
          splitChars={[]}
          {...form.getInputProps("aliases")}
          {...(aliasRefused && { error: <ErrorText of={aliasRefused} /> })}
        />
        {aliasChange.changed && !aliasRefused && <AliasEffect {...aliasChange.effect} />}
        <AliasOffers
          account={account}
          accountName={name}
          aliases={values.aliases}
          guess={guess}
          onAdd={(alias) => form.setFieldValue("aliases", [...values.aliases, alias])}
        />
        {account === null && (
          <Switch
            label={text.midLife}
            {...form.getInputProps("hasOpeningBalance", { type: "checkbox" })}
          />
        )}
        {values.hasOpeningBalance && (
          <>
            <AmountInput
              label={text.openingBalance}
              description={text.openingBalanceHint}
              withAsterisk
              {...form.getInputProps("opening_balance")}
              value={values.opening_balance}
            />
            <TextInput
              type="date"
              label={text.openingDate}
              description={text.openingDateHint}
              withAsterisk
              {...form.getInputProps("opening_balance_date")}
            />
          </>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            {cancel}
          </Button>
          <Button
            type="submit"
            loading={aliasChange.unseen || create.isPending || update.isPending}
          >
            {account ? text.save : labels.add}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
