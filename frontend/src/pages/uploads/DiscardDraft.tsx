import { useNavigate } from "react-router";
import { useMessages } from "../../i18n";
import { ConfirmAction } from "../ConfirmAction";
import { useDiscardDraft } from "./queries";

interface DiscardDraftProps {
  batchId: string;
  accountName: string;
  onCancel: () => void;
}

/** Asks before throwing a Draft away, then returns to the Accounts. */
export function DiscardDraft({ batchId, accountName, onCancel }: DiscardDraftProps) {
  const { draft: text } = useMessages();
  const navigate = useNavigate();
  const discard = useDiscardDraft();

  return (
    <ConfirmAction
      confirm={text.discard}
      destructive
      write={discard}
      failed={text.discardFailed}
      onConfirm={() => discard.mutate({ id: batchId }, { onSuccess: () => navigate("/accounts") })}
      onCancel={onCancel}
    >
      {text.discardWarning(accountName)}
    </ConfirmAction>
  );
}
