// What the app imports from the API layer: the one session, the client it
// carries, the query cache it empties, and the vocabulary from ./client.

import { QueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { ApiError } from "./client";
import { createSession, type SessionStatus } from "./session";

export {
  ApiError,
  type ErrorEnvelope,
  type FieldError,
  fieldErrors,
  type Schemas,
  unwrap,
} from "./client";
export type { SessionStatus } from "./session";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // A refusal (4xx) is the backend's answer, and asking again only delays
      // showing it. A failure may pass, and gets the library's three retries.
      retry: (failures, error) =>
        failures < 3 && !(error instanceof ApiError && error.status < 500),
    },
  },
});

export const session = createSession({
  // Looked up on every call rather than captured once.
  fetch: (request) => fetch(request),
  // Same origin as the API (ADR-0006).
  baseUrl: window.location.origin,
  queryClient,
});

/**
 * Every API call goes through this client, inside a TanStack Query hook: it
 * carries the access token and renews it when it expires.
 */
export const api = session.api;

/** The session status, re-rendering on change: the route guards and the header read it. */
export function useSessionStatus(): SessionStatus {
  return useSyncExternalStore(session.subscribe, session.getStatus);
}
