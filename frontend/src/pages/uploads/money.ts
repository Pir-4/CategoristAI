// Exact arithmetic on money as the backend writes it: text with at most two
// decimals. Never a float, so a zero difference is zero.

function toCents(amount: string): bigint {
  const [whole = "", fraction = ""] = amount.replace("-", "").split(".");
  const cents = BigInt(whole + fraction.padEnd(2, "0"));
  return amount.startsWith("-") ? -cents : cents;
}

/** The whole part, plain or in thousands by one separator throughout, and up to two decimals. */
const AMOUNT = /^(-?)(\d*|\d{1,3}(?:([., '’])\d{3})(?:\3\d{3})*)(?:([.,])(\d{0,2}))?$/;

/**
 * What a User wrote or pasted, as the backend writes money: “£1,234.56” and
 * “1 234,56” are `1234.56`. Null when it is no amount, or could be two:
 * “1,234” is a thousand to one bank and a little over one to another.
 */
export function readAmount(text: string, { allowNegative = true } = {}): string | null {
  const plain = text
    .replace(/\p{Sc}/gu, "")
    // The spaces that do not break, which this app itself writes, included.
    .replace(/\s/g, " ")
    .trim();
  const [, minus, whole = "", thousands, point, decimals = ""] = AMOUNT.exec(plain) ?? [];
  const isOneOfTwo =
    (thousands === "." || thousands === ",") &&
    (point === thousands || (point === undefined && whole.split(thousands).length === 2));
  if (whole + decimals === "" || isOneOfTwo || (minus && !allowNegative)) {
    return null;
  }
  const digits = whole.replace(/\D/g, "") || "0";
  return `${minus}${digits}${decimals && `.${decimals}`}`;
}

/** `amount - other`, as text. */
export function subtract(amount: string, other: string): string {
  const cents = toCents(amount) - toCents(other);
  const digits = String(cents < 0n ? -cents : cents).padStart(3, "0");
  return `${cents < 0n ? "-" : ""}${digits.slice(0, -2)}.${digits.slice(-2)}`;
}
