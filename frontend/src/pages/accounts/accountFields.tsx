// The fields of an Account that can be changed at any time, for whoever offers
// to: the form in the drawer and the Account's own page.

import {
  Alert,
  Input,
  TagsInput,
  type TagsInputProps,
  Text,
  TextInput,
  type TextInputProps,
} from "@mantine/core";
import type { ReactNode, RefObject } from "react";
import { fieldErrors, type Schemas } from "../../api";
import { ErrorText, useMessages } from "../../i18n";
import { AliasEffect } from "./AliasEffect";
import { AliasOffers } from "./AliasOffers";
import type { Account, Institution } from "./queries";
import type { useAliasChange } from "./useAliasChange";

interface NameInputProps extends Omit<TextInputProps, "label"> {
  value: string;
  /** The Account being edited, or null for a new one. */
  account: Account | null;
  accounts: Account[];
}

/** The User's own label. Another open Account may have it too: that is said, not refused. */
export function NameInput({ value, account, accounts, ...props }: NameInputProps) {
  const { accounts: labels, accountForm: text } = useMessages();
  const name = value.trim();
  const taken = accounts.some(
    (each) =>
      each.is_active &&
      each.id !== account?.id &&
      each.name.trim().toLowerCase() === name.toLowerCase(),
  );
  return (
    <>
      <TextInput
        label={labels.name}
        description={text.nameHint}
        withAsterisk
        value={value}
        {...props}
      />
      {taken && <Alert color="yellow">{text.nameTaken(name)}</Alert>}
    </>
  );
}

interface FilingStartInputProps extends Omit<TextInputProps, "type" | "label" | "rightSection"> {
  /** Half a date is in the input alone, not in `value`: its `validity.badInput` says so. */
  field: RefObject<HTMLInputElement | null>;
  value: string;
  onClear: () => void;
}

/** The day an Account is filed from; empty for its beginning. */
export function FilingStartInput({ field, value, onClear, ...props }: FilingStartInputProps) {
  const { accountForm: text } = useMessages();
  return (
    <TextInput
      ref={field}
      type="date"
      label={text.filingStart}
      description={text.filingStartHint}
      rightSection={
        (value !== "" || props.error) && (
          <Input.ClearButton
            aria-label={text.filingStartClear}
            onClick={() => {
              if (field.current) {
                field.current.value = "";
                field.current.focus();
              }
              onClear();
            }}
          />
        )
      }
      value={value}
      {...props}
    />
  );
}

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

interface AliasesInputProps extends Omit<TagsInputProps, "value" | "onChange" | "label"> {
  /** The Account being edited, or null for a new one. */
  account: Account | null;
  /** Its name as typed. */
  accountName: string;
  /** Its bank, once chosen and read. */
  bank: Institution | undefined;
  product: string | null;
  currency: Schemas["Currency"] | null;
  aliases: string[];
  onAliases: (aliases: string[]) => void;
  change: ReturnType<typeof useAliasChange>;
}

/** The Aliases, what saving them does to the transfers already saved, and names to add. */
export function AliasesInput({
  account,
  accountName,
  bank,
  product,
  currency,
  aliases,
  onAliases,
  change,
  error,
  ...props
}: AliasesInputProps) {
  const { accountForm: text } = useMessages();
  const pattern = bank?.products.find((each) => each.name === product)?.alias_pattern;
  const bankPattern = bank?.products.find((each) => each.alias_pattern !== null)?.alias_pattern;
  const guess =
    bank && pattern && accountName !== "" && currency !== null
      ? { bank: bank.name, alias: fillPattern(pattern, currency, accountName) }
      : null;
  const refused = fieldErrors(change.error).aliases;
  return (
    <>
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
        value={aliases}
        onChange={onAliases}
        error={refused ? <ErrorText of={refused} /> : error}
        {...props}
      />
      {change.changed && !refused && <AliasEffect {...change.effect} />}
      <AliasOffers
        account={account}
        accountName={accountName}
        aliases={aliases}
        guess={guess}
        onAdd={(alias) => onAliases([...aliases, alias])}
      />
    </>
  );
}
