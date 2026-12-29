import { Alert, Button, Group, Stack, Text } from "@mantine/core";
import { ApiError } from "../../api";
import { ErrorText, useMessages } from "../../i18n";
import { type Account, useDeleteAccount, useUpdateAccount } from "./queries";

/**
 * Asks before deleting an Account. One with uploads cannot be deleted: the
 * refusal is shown and, while the Account is open, closing it is offered.
 */
export function DeleteAccount({ account, onDone }: { account: Account; onDone: () => void }) {
  const { cancel, deleteAccount } = useMessages();
  const remove = useDeleteAccount();
  const close = useUpdateAccount();
  const refusal = remove.error instanceof ApiError ? remove.error.envelope?.code : undefined;
  const hasUploads = refusal === "account_has_uploads";
  // The latest refusal: closing is only offered after deleting was refused.
  const error = close.error ?? remove.error;

  return (
    <Stack>
      <Text>{deleteAccount.warning(account.name)}</Text>
      {account.aliases.length > 0 && <Text>{deleteAccount.aliasesGo}</Text>}
      {error && (
        <Alert
          color="red"
          title={close.error ? deleteAccount.closeFailed : deleteAccount.deleteFailed}
        >
          <ErrorText of={error} />
          {/* Agreeing to clear Categories belongs to the form, which lists them. */}
          {refusal === "alias_transfer_categorised" && (
            <Text size="sm">{deleteAccount.clearFirst}</Text>
          )}
        </Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          {cancel}
        </Button>
        {hasUploads ? (
          account.is_active && (
            <Button
              loading={close.isPending}
              onClick={() =>
                close.mutate({ id: account.id, is_active: false }, { onSuccess: onDone })
              }
            >
              {deleteAccount.closeInstead}
            </Button>
          )
        ) : (
          <Button
            color="red"
            loading={remove.isPending}
            onClick={() => remove.mutate(account.id, { onSuccess: onDone })}
          >
            {deleteAccount.confirm}
          </Button>
        )}
      </Group>
    </Stack>
  );
}
