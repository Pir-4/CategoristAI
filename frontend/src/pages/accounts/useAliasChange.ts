import { useState } from "react";
import { ApiError } from "../../api";
import type { AgreementNeeded } from "./AliasEffect";
import { type Account, type AliasAgreement, useAliasPreview } from "./queries";

/** Whether two lists claim the same names; their order says nothing. */
function sameAliases(one: string[], other: string[]): boolean {
  return one.length === other.length && one.every((alias) => other.includes(alias));
}

/**
 * Giving an Account these Aliases: what it does to the transfers already
 * saved, and the User's agreement to it. Whoever saves them shows
 * `<AliasEffect {...change.effect} />` while `changed`, saves with what
 * `agree` returns, and hands a refusal to `refused`.
 *
 * `account` is null for one that is not created yet.
 */
export function useAliasChange(account: Account | null, aliases: string[]) {
  const changed = !sameAliases(aliases, account?.aliases ?? []);
  const preview = useAliasPreview(account?.id ?? null, aliases, { enabled: changed });
  // The fingerprint of the conflicts the User agreed to, not a plain yes: a
  // preview read again with others in it is one they have not agreed to.
  const [agreedTo, setAgreedTo] = useState<string | null>(null);
  const [agreementNeeded, setAgreementNeeded] = useState<AgreementNeeded | null>(null);

  // Another list is another question, also when the first one comes back.
  const question = JSON.stringify([account?.id, [...aliases].sort()]);
  const [asked, setAsked] = useState(question);
  if (asked !== question) {
    setAsked(question);
    setAgreedTo(null);
    setAgreementNeeded(null);
  }

  const conflicts = changed ? preview.data : undefined;
  const toClear = conflicts?.categorised_fingerprint ?? null;
  const agreed = toClear !== null && agreedTo === toClear;

  /**
   * The part of the request that carries the agreement, or null when it has to
   * be given first: `AliasEffect` then says so beside its box. A Reimbursement
   * in the way is left to the backend: no box is shown for it.
   */
  function agree(): AliasAgreement | null {
    if (toClear !== null && !agreed && conflicts?.in_reimbursement.total === 0) {
      setAgreementNeeded("agreeMissing");
      return null;
    }
    return { clear_categories: agreed, categorised_fingerprint: agreed ? toClear : null };
  }

  /**
   * The box unticks itself once the preview is read again. This says why
   * beside it: the refusal itself may be shown far from there.
   */
  function refused(error: Error) {
    if (error instanceof ApiError && error.envelope?.code === "alias_transfer_categorised") {
      setAgreementNeeded("agreeOutdated");
    }
  }

  return {
    changed,
    /**
     * What it does is not known yet: nothing is saved before it was shown. A
     * preview that failed holds nothing back, as `AliasEffect` says so.
     */
    unseen: changed && preview.isPending,
    error: changed ? preview.error : null,
    effect: {
      preview,
      agreed,
      onAgree: (yes: boolean) => setAgreedTo(yes ? toClear : null),
      agreementNeeded,
    },
    agree,
    refused,
  };
}
