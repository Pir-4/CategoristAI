// The API's vocabulary: the generated types, the error envelope and `unwrap`,
// which turns a failed call into an ApiError. The client itself, and the
// access token it carries, belong to the session (./session.ts); the app
// imports both from ./index.ts. Types come from ./generated (`make client`);
// never edit those files by hand.

import type { components } from "./generated/schema";

export type Schemas = components["schemas"];

// The backend's error envelope: every operation declares it as its `default`
// response, so its type, `code` values included, comes from the generated
// schema. The runtime check stays: a body that did not come from the backend
// (a proxy's 502 page) is not the envelope whatever the types say.
export type ErrorEnvelope = Schemas["ErrorResponse"];

export function isErrorEnvelope(body: unknown): body is ErrorEnvelope {
  if (typeof body !== "object" || body === null) {
    return false;
  }
  const fields = body as Record<string, unknown>;
  return typeof fields.code === "string" && typeof fields.message === "string";
}

export class ApiError extends Error {
  readonly status: number;
  readonly envelope: ErrorEnvelope | null;

  constructor(status: number, body: unknown) {
    const envelope = isErrorEnvelope(body) ? body : null;
    // A body that is not the envelope (a proxy's 502 page, say) still gets a
    // message the UI can show.
    super(envelope?.message ?? `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.envelope = envelope;
  }
}

type ApiResult<T> =
  | { data: T; error?: never; response: Response }
  | { data?: never; error: unknown; response: Response };

/** Await a client call: its data on success, an ApiError otherwise. */
export async function unwrap<T>(call: Promise<ApiResult<T>>): Promise<T> {
  const { data, error, response } = await call;
  if (error !== undefined) {
    throw new ApiError(response.status, error);
  }
  return data as T;
}

/** One broken rule of a 422: Pydantic's id for it, its numbers, and its English text. */
export interface FieldError {
  type: string;
  msg: string;
  ctx: Record<string, unknown>;
}

const VALIDATION_FAILED: Schemas["ErrorCode"] = "request_validation_failed";

/**
 * A 422's errors, keyed by the request body field each one names, for a
 * form to show beside its fields. The length rules live in the Pydantic
 * schemas only; this is how a form learns them. A field of a thing in a list,
 * as the first purchase of a split is sent, goes by its own name. Nothing for
 * any other error.
 */
export function fieldErrors(error: unknown): Record<string, FieldError> {
  if (!(error instanceof ApiError) || error.envelope?.code !== VALIDATION_FAILED) {
    return {};
  }
  const errors = error.envelope.details?.errors;
  if (!Array.isArray(errors)) {
    return {};
  }
  const byField: Record<string, FieldError> = {};
  for (const item of errors as (Partial<FieldError> & { loc?: unknown })[]) {
    const [where, outer, index, inner] = Array.isArray(item.loc) ? item.loc : [];
    const field = typeof index === "number" && typeof inner === "string" ? inner : outer;
    if (where === "body" && typeof field === "string" && typeof item.msg === "string") {
      byField[field] ??= { type: item.type ?? "", msg: item.msg, ctx: item.ctx ?? {} };
    }
  }
  return byField;
}
