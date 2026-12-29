import { Button } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { ErrorText, Message, useMessages } from "../../i18n";
import { type TransferName, useMarkName } from "./queries";

/**
 * Says that a name is not one of the User's Accounts, or takes that back.
 * Without a question: it changes no transfer, and the name stays within reach.
 */
export function OutsideButton({ name: { name, is_outside } }: { name: TransferName }) {
  const { transferNames: text } = useMessages();
  const mark = useMarkName();
  return (
    <Button
      size="compact-sm"
      variant="light"
      color={is_outside ? "gray" : "red"}
      miw="max-content"
      aria-label={is_outside ? text.takeBackName(name) : text.notMineName(name)}
      loading={mark.isPending}
      onClick={() =>
        mark.mutate(
          { name, is_outside: !is_outside },
          {
            onError: (error) =>
              notifications.show({
                color: "red",
                title: <Message of={(m) => m.transferNames.markFailed} />,
                message: <ErrorText of={error} />,
              }),
          },
        )
      }
    >
      {is_outside ? text.takeBack : text.notMine}
    </Button>
  );
}
