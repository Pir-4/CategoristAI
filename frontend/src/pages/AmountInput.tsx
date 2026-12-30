import { TextInput, type TextInputProps } from "@mantine/core";
import type { ChangeEvent } from "react";
import { Message } from "../i18n";
import { readAmount } from "./uploads/money";

interface AmountInputProps extends Omit<TextInputProps, "value" | "onChange" | "type"> {
  /** As it is in the field. What it amounts to is `readAmount`'s to say. */
  value: string;
  onChange: (value: string) => void;
  allowNegative?: boolean;
}

/** An amount that is still being typed: `-`, `12`, `12.`, `12,3`. */
const TYPED = /^-?\d*([.,]\d{0,2})?$/;

/**
 * A field for money. Typing brings in only what an amount is made of, with a
 * point or a comma. A whole amount set in one go (pasted, dictated, filled in
 * by the browser) is written out plainly when it can be read, and otherwise
 * stays as it came with a word about it: never turned into another number, as
 * Mantine's NumberInput does by dropping what it does not expect.
 */
export function AmountInput({
  value,
  onChange,
  allowNegative = true,
  error,
  ...others
}: AmountInputProps) {
  function understood(text: string): string | null {
    if (text.startsWith("-") && !allowNegative) {
      return null;
    }
    // Before `readAmount`, which would finish “12.” as “12”.
    return TYPED.test(text) ? text.replace(",", ".") : readAmount(text, { allowNegative });
  }
  const unread = understood(value) === null;

  function change(event: ChangeEvent<HTMLInputElement>) {
    const field = event.currentTarget;
    const { inputType, data } = event.nativeEvent as InputEvent;
    const oneKey = inputType === "insertText" && data?.length === 1;
    const text = field.value;
    // A key that does not fit does nothing, unless it mends what does not fit.
    const next = understood(text) ?? (oneKey && !unread ? value : text);
    if (next !== text) {
      // Here, for React would send the cursor to the end: it stays before what
      // it was before.
      const cursor = Math.max(0, next.length - (text.length - (field.selectionEnd ?? text.length)));
      field.value = next;
      field.setSelectionRange(cursor, cursor);
    }
    onChange(next);
  }

  return (
    <TextInput
      inputMode="decimal"
      {...others}
      value={value}
      onChange={change}
      error={unread ? <Message of={(m) => m.amountUnread} /> : error}
    />
  );
}
