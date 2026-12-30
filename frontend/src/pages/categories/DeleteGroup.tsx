import { useMessages } from "../../i18n";
import { ConfirmAction } from "../ConfirmAction";
import { type CategoryGroup, useDeleteGroup } from "./queries";

/** Says what deleting a group keeps before it is done. */
export function DeleteGroup({ group, onDone }: { group: CategoryGroup; onDone: () => void }) {
  const { deleteGroup: text } = useMessages();
  const remove = useDeleteGroup();
  return (
    <ConfirmAction
      confirm={text.confirm}
      destructive
      write={remove}
      failed={text.failed}
      onConfirm={() => remove.mutate(group.id, { onSuccess: onDone })}
      onCancel={onDone}
    >
      {text.what(group.name)}
    </ConfirmAction>
  );
}
