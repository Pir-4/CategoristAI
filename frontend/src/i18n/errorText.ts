import { ApiError, type FieldError } from "../api/client";
import type { Messages } from "./en";

/**
 * What to tell the User about a failure, in the language of `messages`. The
 * backend answers in English beside a stable `code` (and, in a 422, the rule
 * broken): the translation goes by those, and its text stands in for a
 * refusal the language does not list.
 */
export function errorText(error: Error | FieldError, { errors }: Messages): string {
  if (error instanceof ApiError) {
    return error.envelope === null
      ? errors.failed(error.status)
      : (errors.byCode[error.envelope.code] ?? error.envelope.message);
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
