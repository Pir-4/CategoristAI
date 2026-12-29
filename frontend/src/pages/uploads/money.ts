// Exact arithmetic on money as the backend writes it: text with at most two
// decimals. Never a float, so a zero difference is zero.

function toCents(amount: string): bigint {
  const [whole = "", fraction = ""] = amount.replace("-", "").split(".");
  const cents = BigInt(whole + fraction.padEnd(2, "0"));
  return amount.startsWith("-") ? -cents : cents;
}

/** Whether a text being typed is a whole amount yet: not empty, not a lone minus. */
export function isAmount(text: string): boolean {
  return /\d/.test(text);
}

/** `amount - other`, as text. */
export function subtract(amount: string, other: string): string {
  const cents = toCents(amount) - toCents(other);
  const digits = String(cents < 0n ? -cents : cents).padStart(3, "0");
  return `${cents < 0n ? "-" : ""}${digits.slice(0, -2)}.${digits.slice(-2)}`;
}
