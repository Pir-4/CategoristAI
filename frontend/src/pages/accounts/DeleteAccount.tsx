import { Alert, Button, Group, Stack, Text } from "@mantine/core";
import { ApiError } from "../../api";
import { type Account, useDeleteAccount, useUpdateAccount } from "./queries";

/**
 * Asks before deleting an Account. One with uploads cannot be deleted: the
 * refusal is shown and, while the Account is open, closing it is offered.
 */
export function DeleteAccount({ account, onDone }: { account: Account; onDone: () => void }) {
  const remove = useDeleteAccount();
  const close = useUpdateAccount();
  const hasUploads =
    remove.error instanceof ApiError && remove.error.envelope?.code === "account_has_uploads";
  // The latest refusal: closing is only offered after deleting was refused.
  const error = close.error ?? remove.error;

  return (
    <Stack>
      <Text>
        “{account.name}” will be deleted together with its opening balance. This cannot be undone.
      </Text>
      {error && (
        <Alert
          color="red"
          title={close.error ? "Could not close the account" : "Could not delete the account"}
        >
          {error.message}
        </Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          Cancel
        </Button>
        {hasUploads ? (
          account.is_active && (
            <Button
              loading={close.isPending}
              onClick={() =>
                close.mutate({ id: account.id, is_active: false }, { onSuccess: onDone })
              }
            >
              Close account instead
            </Button>
          )
        ) : (
          <Button
            color="red"
            loading={remove.isPending}
            onClick={() => remove.mutate(account.id, { onSuccess: onDone })}
          >
            Delete
          </Button>
        )}
      </Group>
    </Stack>
  );
}
