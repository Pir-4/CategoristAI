import { ApiError, type ErrorEnvelope, type FieldError, type Schemas } from "../api/client";
import type { Messages } from "./en";

/** What the backend says in English beside a stable `code`, in the language of `messages`. */
function byCode(
  { code, message, details }: ErrorEnvelope | Schemas["UploadIssue"],
  { errors }: Messages,
): string {
  const translated = errors.byCode[code] ?? message;
  return typeof translated === "function" ? translated(details ?? {}) : translated;
}

/** Why a row of a statement was not imported. */
export function issueText(issue: Schemas["UploadIssue"], messages: Messages): string {
  return byCode(issue, messages);
}

/**
 * What to tell the User about a failure, in the language of `messages`. The
 * backend answers in English beside a stable `code` (and, in a 422, the rule
 * broken): the translation goes by those, and its text stands in for a
 * refusal the language does not list.
 */
export function errorText(error: Error | FieldError, messages: Messages): string {
  const { errors } = messages;
  if (error instanceof ApiError) {
    if (error.envelope === null) {
      return errors.failed(error.status);
    }
    return byCode(error.envelope, messages);
  }
  if (error instanceof TypeError) {
    // What `fetch` rejects with when no answer came; its text is the browser's.
    return errors.unreachable;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return errors.byRule[error.type]?.(error.ctx) ?? error.msg;
}
