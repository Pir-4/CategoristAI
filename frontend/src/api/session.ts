// The session: the one owner of the access token (ADR-0007).
//
// The refresh token is an httpOnly cookie the page never sees; the browser
// sends it to /api/v1/auth/* by itself. The access token lives here, in
// memory, and nowhere else: nothing outside this module reads or writes it.
// The app gets an `api` client that attaches it to every request.

import type { QueryClient } from "@tanstack/react-query";
import createClient from "openapi-fetch";
import { isErrorEnvelope, type Schemas, unwrap } from "./client";
import type { paths } from "./generated/schema";

/**
 * `restoring` until the first refresh has answered: the app shows a loader.
 * `signedOut`: there is no session, or it could not be renewed - Log in may
 * return the User where they were. `loggedOut`: the User ended it - nothing of
 * where they were is kept for whoever uses the browser next.
 */
export type SessionStatus = "restoring" | "signedIn" | "signedOut" | "loggedOut";

type Fetch = (request: Request) => Promise<Response>;

interface SessionDeps {
  /** The network. The app passes the browser's `fetch`; tests a fake backend. */
  fetch: Fetch;
  /** The API's origin. The app passes `location.origin` (same origin, ADR-0006). */
  baseUrl: string;
  /** Emptied whenever the session ends, so no User's data outlives it. */
  queryClient: QueryClient;
}

export function createSession({ fetch, baseUrl, queryClient }: SessionDeps) {
  let accessToken: string | null = null;
  let status: SessionStatus = "restoring";
  const listeners = new Set<() => void>();

  function setStatus(next: SessionStatus): void {
    status = next;
    for (const listener of listeners) {
      listener();
    }
  }

  // Which session a request belongs to. It changes whenever one session ends
  // or another begins, so an answer that arrives late is not mistaken for one
  // about the session now in place.
  let generation = 0;

  function signIn(token: string): void {
    accessToken = token;
    setStatus("signedIn");
  }

  /** A new session from credentials: a different one from whatever came before. */
  function begin(token: string): void {
    generation += 1;
    signIn(token);
  }

  /** The one way a session ends: no token, no cached data, and the app told. */
  function signOut(ending: "signedOut" | "loggedOut" = "signedOut"): void {
    generation += 1;
    accessToken = null;
    queryClient.clear();
    setStatus(ending);
  }

  // The auth endpoints go through a client of their own, with no access
  // token and no renewal: /auth/refresh answers `token_expired` for an expired
  // refresh token, and renewing that would call refresh again, forever.
  const auth = createClient<paths>({ baseUrl, fetch });

  // At most one refresh in flight. Rotation is why: the backend deletes the
  // presented refresh token, so a second refresh sent alongside the first
  // would present a deleted token and end the session.
  let refreshing: Promise<boolean> | null = null;

  function refresh(): Promise<boolean> {
    refreshing ??= (async () => {
      try {
        const { data, response } = await auth.POST("/api/v1/auth/refresh");
        if (data !== undefined) {
          signIn(data.access_token);
          return true;
        }
        // Refused: the cookie is gone or expired, and the session with it.
        // Anything else (a 502 while the backend restarts) refused nothing:
        // this request fails, the session stays, and the next one may renew.
        if (response.status === 401) {
          signOut();
        }
        return false;
      } finally {
        refreshing = null;
      }
    })();
    return refreshing;
  }

  function withToken(request: Request, token: string | null): Request {
    if (token !== null) {
      request.headers.set("Authorization", `Bearer ${token}`);
    }
    return request;
  }

  async function authorizedFetch(request: Request): Promise<Response> {
    // Kept unsent: a request body can be read only once. The copy costs the
    // body's size in memory for every call; statements are small enough.
    const retry = request.clone();
    const sentIn = generation;
    const response = await fetch(withToken(request, accessToken));
    if (!(await isTokenExpired(response))) {
      return response;
    }
    // A session that ended while this request was out is not renewed for it.
    if (sentIn !== generation || !(await refresh())) {
      return response;
    }
    // Once: whatever the retry answers is the answer.
    return fetch(withToken(retry, accessToken));
  }

  return {
    /** The client every screen uses: it carries the access token. */
    api: createClient<paths>({ baseUrl, fetch: authorizedFetch }),

    getStatus: (): SessionStatus => status,

    /** Call `listener` whenever the status changes; returns the unsubscribe. */
    subscribe(listener: () => void): () => void {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },

    /**
     * On start: one refresh decides whether a session survives from before.
     * Never rejects: if the backend cannot be reached, the User is signed out
     * and can log in again, which is better than a loader that never ends.
     */
    async restore(): Promise<void> {
      try {
        await refresh();
      } catch {
        // Unreachable: decided below like any other answer that is not a session.
      }
      if (status === "restoring") {
        signOut();
      }
    },

    /** Throws an ApiError for the form to show; the cookie is set by the browser. */
    async logIn(body: Schemas["LoginRequest"]): Promise<void> {
      const tokens = await unwrap(auth.POST("/api/v1/auth/login", { body }));
      begin(tokens.access_token);
    },

    /** Signs the new User in: the backend answers registration like a login. */
    async signUp(body: Schemas["UserCreate"]): Promise<void> {
      const tokens = await unwrap(auth.POST("/api/v1/auth/register", { body }));
      begin(tokens.access_token);
    },

    /**
     * Ends the session on the backend, then here, whatever the backend said:
     * the button must always work. If the call never reached the backend, the
     * cookie it would have cleared survives, and that error is rethrown so the
     * app can say so; the local session is cleared either way.
     */
    async logOut(): Promise<void> {
      // A refresh in flight will set a new cookie when it answers: wait for
      // it, so the logout revokes that one and not the one it replaces.
      await refreshing?.catch(() => undefined);
      try {
        await auth.POST("/api/v1/auth/logout");
      } finally {
        signOut("loggedOut");
      }
    },
  };
}

const TOKEN_EXPIRED: Schemas["ErrorCode"] = "token_expired";

/** Only an expired access token is worth a refresh; any other 401 is final. */
async function isTokenExpired(response: Response): Promise<boolean> {
  if (response.status !== 401) {
    return false;
  }
  const body: unknown = await response
    .clone()
    .json()
    .catch(() => null);
  return isErrorEnvelope(body) && body.code === TOKEN_EXPIRED;
}
