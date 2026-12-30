import { useMessages } from "../../i18n";
import { ConfirmAction } from "../ConfirmAction";
import { type Category, useUpdateCategory } from "./queries";

/** Says what archiving keeps before it is done. */
export function ArchiveCategory({ category, onDone }: { category: Category; onDone: () => void }) {
  const { archiveCategory: text } = useMessages();
  const archive = useUpdateCategory();
  return (
    <ConfirmAction
      confirm={text.confirm}
      write={archive}
      failed={text.failed}
      onConfirm={() => archive.mutate({ id: category.id, is_active: false }, { onSuccess: onDone })}
      onCancel={onDone}
    >
      {text.what(category.name)}
    </ConfirmAction>
  );
}
