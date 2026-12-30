// The session module through its public interface and the API client it
// hands out. Only `fetch` is replaced: it is the network. Each test tells the
// fake backend to issue and check access tokens the way the real one does, and
// then reads which requests reached it.

import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { type Call, fakeBackend, type Routes, refusal, tokens } from "../testing/backend";
import type { Schemas } from "./client";
import { createSession } from "./session";

const ORIGIN = "https://app.test";

/** A network that cannot reach the backend: fetch rejects, as the browser's does. */
const unreachable = () => {
  throw new TypeError("Failed to fetch");
};

/** A response that settles only when the test says so. */
function held<R>(answer: () => R) {
  let release: () => void = () => {};
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  return {
    route: async () => {
      await released;
      return answer();
    },
    release: () => release(),
  };
}

/**
 * /users/me as the backend answers it: data for the token named, an expired
 * token refused for any other, and no header at all refused as such.
 */
function me(validToken: string) {
  return ({ bearer }: Call<"GET /users/me">) => {
    if (bearer === null) {
      return refusal(401, "http_error");
    }
    return bearer === validToken
      ? { id: "u1", login: "auto_test_x", created_at: "2026-12-26T00:00:00Z" }
      : refusal(401, "token_expired");
  };
}

function start(routes: Routes) {
  const backend = fakeBackend(routes);
  const queryClient = new QueryClient();
  const session = createSession({ fetch: backend.fetch, baseUrl: ORIGIN, queryClient });
  return { backend, queryClient, session };
}

const CREDENTIALS = { login: "auto_test_x", password: "auto_test_password" };

describe("restore", () => {
  it("signs the User in when the refresh cookie is still good", async () => {
    // Given a browser whose cookie the backend still honours.
    const { backend, session } = start({
      "POST /auth/refresh": () => tokens("restored"),
      "GET /users/me": me("restored"),
    });
    expect(session.getStatus()).toBe("restoring");

    // When the app starts.
    await session.restore();

    // Then the User is signed in, and requests carry the restored token.
    expect(session.getStatus()).toBe("signedIn");
    await session.api.GET("/api/v1/users/me");
    expect(backend.sent("GET /users/me").at(-1)?.bearer).toBe("restored");
  });

  it.each([
    ["refuses the cookie", () => refusal(401, "refresh_token_invalid")],
    // The loader must end even when the backend is down: Log in, not a spinner.
    ["fails", () => refusal(502, "internal_error")],
    ["cannot be reached", unreachable],
  ] as const)("signs the User out when the backend %s", async (_case, refresh) => {
    // Given a browser whose cookie does not restore a session.
    const { session } = start({ "POST /auth/refresh": refresh });

    // When the app starts.
    await session.restore();

    // Then the User is signed out.
    expect(session.getStatus()).toBe("signedOut");
  });
});

/** A signed-in session whose access token the backend has since let expire. */
async function signedInWithAnExpiredToken(routes: Routes) {
  const started = start({
    "POST /auth/login": () => tokens("expired"),
    ...routes,
  });
  await started.session.logIn(CREDENTIALS);
  return started;
}

describe("renewal", () => {
  it("retries a request that failed on an expired token after one refresh", async () => {
    // Given a session whose access token has expired.
    const { backend, session } = await signedInWithAnExpiredToken({
      "POST /auth/refresh": () => tokens("fresh"),
      "GET /users/me": me("fresh"),
    });

    // When a screen asks for data.
    const { data } = await session.api.GET("/api/v1/users/me");

    // Then it gets the data: refreshed once, retried once with the new token.
    expect(data?.login).toBe("auto_test_x");
    expect(backend.sent("POST /auth/refresh")).toHaveLength(1);
    expect(backend.sent("GET /users/me")).toHaveLength(2);
    expect(backend.sent("GET /users/me").at(-1)?.bearer).toBe("fresh");
  });

  it("sends an uploaded file again whole when its token had expired", async () => {
    // A body can be read only once, and the refused request has read it.
    const names: string[] = [];
    const { session } = await signedInWithAnExpiredToken({
      "POST /auth/refresh": () => tokens("fresh"),
      "POST /uploads": async ({ request, bearer }) => {
        const file = (await request.formData()).get("upload_file") as File;
        names.push(`${file.name}: ${await file.text()}`);
        return bearer === "fresh"
          ? Response.json({ batch_id: "b1" } satisfies Partial<Schemas["UploadResult"]>)
          : refusal(401, "token_expired");
      },
    });

    // When a statement is uploaded.
    const form = new FormData();
    form.append("upload_file", new File(["a,b"], "statement.csv"));
    const { data } = await session.api.POST("/api/v1/uploads", {
      params: { query: { account_id: "a1" } },
      body: { upload_file: "" },
      bodySerializer: () => form,
    });

    // Then the retry carried the same file, and it was taken.
    expect(data?.batch_id).toBe("b1");
    expect(names).toEqual(["statement.csv: a,b", "statement.csv: a,b"]);
  });

  it("shares one refresh between requests that expire at the same moment", async () => {
    // Rotation is why: a second refresh would present the token the first
    // one has just deleted, and end the session.
    const { backend, session } = await signedInWithAnExpiredToken({
      // Slow enough that both expiries are seen while it is in flight.
      "POST /auth/refresh": async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
        return tokens("fresh");
      },
      "GET /users/me": me("fresh"),
    });

    // When two screens ask for data at the same moment, both on the old token.
    const [first, second] = await Promise.all([
      session.api.GET("/api/v1/users/me"),
      session.api.GET("/api/v1/users/me"),
    ]);

    // Then one refresh served both, and both got their data.
    expect(backend.sent("POST /auth/refresh")).toHaveLength(1);
    expect(first.data?.login).toBe("auto_test_x");
    expect(second.data?.login).toBe("auto_test_x");
  });

  it("retries at most once", async () => {
    // Given a backend that refuses even the renewed token as expired.
    const { backend, session } = await signedInWithAnExpiredToken({
      "POST /auth/refresh": () => tokens("fresh"),
      "GET /users/me": () => refusal(401, "token_expired"),
    });

    // When a screen asks for data.
    const { response } = await session.api.GET("/api/v1/users/me");

    // Then the caller gets the refusal, not a loop.
    expect(response.status).toBe(401);
    expect(backend.sent("POST /auth/refresh")).toHaveLength(1);
    expect(backend.sent("GET /users/me")).toHaveLength(2);
  });

  it("does not refresh on a 401 that is not an expired token", async () => {
    // Given a token the backend refuses as invalid: renewing will not fix it.
    const { backend, session } = await signedInWithAnExpiredToken({
      "POST /auth/refresh": () => tokens("fresh"),
      "GET /users/me": () => refusal(401, "invalid_token"),
    });

    // When a screen asks for data.
    const { response } = await session.api.GET("/api/v1/users/me");

    // Then the refusal is final: no refresh.
    expect(response.status).toBe(401);
    expect(backend.sent("POST /auth/refresh")).toHaveLength(0);
  });
});

describe("a refresh that fails without refusing", () => {
  it("keeps the session when the backend fails to answer the refresh", async () => {
    // Given a session whose access token expired while the backend restarts.
    const { backend, queryClient, session } = await signedInWithAnExpiredToken({
      "POST /auth/refresh": () => refusal(502, "internal_error"),
      "GET /users/me": me("fresh"),
    });
    queryClient.setQueryData(["users", "me"], { login: "auto_test_x" });

    // When a screen asks for data.
    const { response } = await session.api.GET("/api/v1/users/me");

    // Then that request fails, but the session and its data stay: the cookie
    // was never refused, so the next request may renew it.
    expect(response.status).toBe(401);
    expect(session.getStatus()).toBe("signedIn");
    expect(queryClient.getQueryData(["users", "me"])).toEqual({ login: "auto_test_x" });
    expect(backend.sent("POST /auth/refresh")).toHaveLength(1);
  });
});

describe("the end of a session", () => {
  it("clears the session and says so when the refresh is refused", async () => {
    // Given a session whose refresh cookie the backend no longer honours.
    const { backend, session } = await signedInWithAnExpiredToken({
      "POST /auth/refresh": () => refusal(401, "token_expired"),
      "GET /users/me": me("fresh"),
    });
    const seen: string[] = [];
    session.subscribe(() => seen.push(session.getStatus()));

    // When a request fails on the expired access token.
    const { response } = await session.api.GET("/api/v1/users/me");

    // Then the caller gets the refusal, the app is told the User is signed
    // out (it sends them to Log in), and the old token is not sent again.
    expect(response.status).toBe(401);
    expect(seen).toEqual(["signedOut"]);
    await session.api.GET("/api/v1/users/me");
    expect(backend.sent("GET /users/me").at(-1)?.bearer).toBeNull();
  });

  it.each([
    ["answers with an error", () => refusal(500, "internal_error")],
    ["cannot be reached", unreachable],
  ] as const)("logs out locally even when the logout endpoint %s", async (_case, logout) => {
    // Given a signed-in User with data in the query cache.
    const { backend, queryClient, session } = await signedInWithAnExpiredToken({
      "POST /auth/logout": logout,
      "GET /users/me": me("expired"),
    });
    queryClient.setQueryData(["users", "me"], { login: "auto_test_x" });

    // When they log out and the backend fails them. An unreachable backend is
    // reported: its cookie survives, which the app may want to say.
    await session.logOut().catch(() => undefined);

    // Then the endpoint was asked, and nothing of the session is left behind:
    // not the status, not the token, not the data they saw.
    expect(backend.sent("POST /auth/logout")).toHaveLength(1);
    expect(session.getStatus()).toBe("loggedOut");
    expect(queryClient.getQueryCache().getAll()).toEqual([]);
    await session.api.GET("/api/v1/users/me");
    expect(backend.sent("GET /users/me").at(-1)?.bearer).toBeNull();
  });

  it("logs out only after a refresh in flight has answered", async () => {
    // The refresh's answer sets a new cookie. A logout sent before it would
    // revoke the old one and leave the new one alive: a reload would then
    // restore the session the User just ended.
    let refreshAnswered = false;
    let logoutWaited = false;
    const refresh = held(() => {
      refreshAnswered = true;
      return tokens("fresh");
    });
    const { backend, session } = await signedInWithAnExpiredToken({
      "POST /auth/refresh": refresh.route,
      "POST /auth/logout": () => {
        logoutWaited = refreshAnswered;
        return undefined;
      },
      "GET /users/me": me("fresh"),
    });
    // Given a renewal in flight.
    const request = session.api.GET("/api/v1/users/me");
    await vi.waitFor(() => expect(backend.sent("POST /auth/refresh")).toHaveLength(1));

    // When the User logs out, and the refresh answers only afterwards.
    const loggingOut = session.logOut();
    refresh.release();
    await Promise.all([loggingOut, request]);

    // Then the logout went out after the refresh, and the User is logged out.
    expect(logoutWaited).toBe(true);
    expect(session.getStatus()).toBe("loggedOut");
  });

  it("does not renew a session that ended while a request was in flight", async () => {
    // Given a request on the old token still waiting for its answer.
    const answer = held(() => refusal(401, "token_expired"));
    const { backend, session } = await signedInWithAnExpiredToken({
      "GET /users/me": answer.route,
      "POST /auth/logout": () => undefined,
      "POST /auth/refresh": () => tokens("fresh"),
    });
    const request = session.api.GET("/api/v1/users/me");
    await vi.waitFor(() => expect(backend.sent("GET /users/me")).toHaveLength(1));

    // When the User logs out, and only then does the request fail as expired.
    await session.logOut();
    answer.release();
    const { response } = await request;

    // Then that late expiry does not refresh the ended session back to life.
    expect(response.status).toBe(401);
    expect(backend.sent("POST /auth/refresh")).toHaveLength(0);
    expect(session.getStatus()).toBe("loggedOut");
  });
});

describe("sign up", () => {
  it("signs the new User in", async () => {
    // Given a backend that registers the User and issues a token.
    const { backend, session } = start({
      "POST /auth/register": () => tokens("registered"),
      "GET /users/me": me("registered"),
    });

    // When they sign up.
    await session.signUp(CREDENTIALS);

    // Then they are signed in, and requests carry the new token.
    expect(session.getStatus()).toBe("signedIn");
    await session.api.GET("/api/v1/users/me");
    expect(backend.sent("GET /users/me").at(-1)?.bearer).toBe("registered");
  });
});
