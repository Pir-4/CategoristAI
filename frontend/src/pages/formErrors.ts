import { ApiError, type ErrorEnvelope, fieldErrors } from "../api";

/**
 * Where a failed submit's message goes: beside the fields this form shows, or,
 * when it names none of them, into the form's Alert. A message for a field the
 * form does not render would otherwise vanish.
 *
 * `onField` puts a refusal code on a field of its own: the backend sends it as
 * a plain error, not as a 422 naming the field (a login already taken).
 */
export function placeError<F extends string>(
  error: Error,
  fields: readonly F[],
  onField: Partial<Record<ErrorEnvelope["code"], F>> = {},
): { byField: Partial<Record<F, string>>; alert: string | null } {
  const all = fieldErrors(error);
  const byField: Partial<Record<F, string>> = {};
  for (const field of fields) {
    if (all[field] !== undefined) {
      byField[field] = all[field];
    }
  }
  const code = error instanceof ApiError ? error.envelope?.code : undefined;
  const codeField = code === undefined ? undefined : onField[code];
  if (codeField !== undefined) {
    byField[codeField] = error.message;
  }
  return { byField, alert: Object.keys(byField).length === 0 ? error.message : null };
}
