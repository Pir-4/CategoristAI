import { Text } from "@mantine/core";
import { useFormat, useMessages } from "../../i18n";
import { whole } from "../tables";
import { subtract } from "../uploads/money";
import type { Balance } from "./queries";

/** What pending payments move the Balance by, or null when there are none. */
export function pendingIn(balance: Balance): string | null {
  const pending = subtract(balance.available, balance.booked);
  return Number(pending) === 0 ? null : pending;
}

/**
 * The Available Balance, the one the banking app shows and the User compared
 * when confirming. Under it is the pending money it counts, not the Booked
 * Balance: a second total beside the first was taken for a riddle.
 */
export function BalanceFigures({ balance }: { balance: Balance }) {
  const { accounts: text } = useMessages();
  const format = useFormat();
  if (!balance.has_history) {
    return (
      <Text size="sm" c="dimmed">
        {text.nothingConfirmed}
      </Text>
    );
  }
  const pending = pendingIn(balance);
  return (
    <>
      <Text size="sm" fw={600} style={whole}>
        {format.money(balance.available, balance.currency)}
      </Text>
      {pending !== null && (
        <Text size="xs" c="dimmed">
          {text.pendingCounted(format.money(pending, balance.currency))}
        </Text>
      )}
    </>
  );
}
