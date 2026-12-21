// The one hand-written module between the app and the API: it creates the
// client, attaches the bearer token and turns a failed call into an ApiError.
// Everything else calls `api.GET("/api/v1/...")` and never builds a URL itself.
// Types come from ./generated (`make client`); never edit those files by hand.

import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./generated/schema";

export type Schemas = components["schemas"];

// Paths in the generated types already start with /api/v1, and the app is
// served from the same origin as the API (ADR-0006), so no base URL.
export const api = createClient<paths>();

// In memory only, by design until the real login branch decides where the
// token lives: a page reload logs out.
let accessToken: string | null = null;

export function setAccessToken(token: string): void {
  accessToken = token;
}

const bearerAuth: Middleware = {
  onRequest({ request }) {
    if (accessToken !== null) {
      request.headers.set("Authorization", `Bearer ${accessToken}`);
    }
    return request;
  },
};
api.use(bearerAuth);

// The backend's error envelope (app/api/errors.py, `_error_response`). Its
// exception handlers build it, so it is not in the OpenAPI document and is
// declared here by hand: keep the two in step until the backend declares it.
export interface ErrorEnvelope {
  code: string;
  message: string;
  request_id: string | null;
  details: Record<string, unknown> | null;
}

function isErrorEnvelope(body: unknown): body is ErrorEnvelope {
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
