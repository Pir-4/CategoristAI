// The fake network of every test: a small backend that answers like the real
// one. Its addresses, answers and bodies are the generated client's types, so
// a changed API fails the type check here instead of leaving a fake that lies.

import { expect, onTestFinished } from "vitest";
import type { Schemas } from "../api/client";
import type { paths } from "../api/generated/schema";

const API = "/api/v1";

type Method = "get" | "post" | "put" | "patch" | "delete";

/** Every operation of the API by "METHOD /path", the path as the schema writes it, without the prefix. */
type Operations = {
  [Path in keyof paths as Path extends `${typeof API}${string}` ? Path : never]: {
    [M in Method as [Required<paths[Path]>[M]] extends [never] ? never : M]: Required<
      paths[Path]
    >[M];
  };
};
type Address = {
  [Path in keyof Operations]: `${Uppercase<keyof Operations[Path] & string>} ${WithoutPrefix<Path>}`;
}[keyof Operations];
type WithoutPrefix<Path> = Path extends `${typeof API}${infer Rest}` ? Rest : never;
type Operation<A extends Address> = A extends `${infer M} ${infer Rest}`
  ? `${typeof API}${Rest}` extends infer Path extends keyof Operations
    ? Operations[Path][Lowercase<M> & keyof Operations[Path]]
    : never
  : never;

/** What the operation answers with, or `undefined` where it answers with nothing (204). */
type Answer<A extends Address> =
  Operation<A> extends { responses: { 200: { content: { "application/json": infer Data } } } }
    ? Data
    : undefined;

/** One request as the backend read it. */
export interface Call<A extends Address> {
  /** The values in the address: `{ batch_id: "b1" }`. */
  path: Operation<A> extends { parameters: { path: infer Path } }
    ? { [Name in keyof Path]: string }
    : Record<string, never>;
  query: URLSearchParams;
  /** The JSON body, or `undefined` without one. A form is read from `request`. */
  body: Operation<A> extends { requestBody: { content: { "application/json": infer Body } } }
    ? Body
    : undefined;
  /** The access token it carried, or null. */
  bearer: string | null;
  request: Request;
}

/** The data itself, or a `Response` for anything else: a `refusal`, a proxy's page. */
type Reply<A extends Address> = Answer<A> | Response;

export type Routes = {
  [A in Address]?: (call: Call<A>) => Reply<A> | Promise<Reply<A>>;
};

/** The backend's "no", in its error envelope. */
export function refusal(
  status: number,
  code: Schemas["ErrorCode"],
  details: Schemas["ErrorResponse"]["details"] = null,
): Response {
  const envelope: Schemas["ErrorResponse"] = { code, message: code, request_id: "req", details };
  return Response.json(envelope, { status });
}

/** The body of a login, registration or refresh that issued this access token. */
export function tokens(accessToken: string): Schemas["TokenResponse"] {
  return { token_type: "bearer", access_token: accessToken };
}

/** The path of a request, without the prefix. */
function pathOf(request: Request): string {
  return new URL(request.url).pathname.replace(API, "");
}

/** The values a path carries where the template has `{names}`, or null when it is another path. */
function match(template: string, path: string): Record<string, string> | null {
  const names = template.split("/");
  const values = path.split("/");
  if (names.length !== values.length) {
    return null;
  }
  const params: Record<string, string> = {};
  for (const [index, name] of names.entries()) {
    const value = values[index] ?? "";
    if (name.startsWith("{")) {
      params[name.slice(1, -1)] = decodeURIComponent(value);
    } else if (name !== value) {
      return null;
    }
  }
  return params;
}

async function readJson(request: Request): Promise<unknown> {
  const isJson = request.headers.get("Content-Type")?.includes("application/json");
  return isJson ? request.clone().json() : undefined;
}

/**
 * A backend on the fake network, for one test. It answers the routes given and
 * records what reached them. A route is a function, so it can answer from what
 * an earlier request changed.
 *
 * A request without a route is refused like an unreachable network, and fails
 * the test when it ends: the app may well show an error and go on.
 */
export function fakeBackend(routes: Routes) {
  // The types tie an address to its call; inside, every route is looked up by text.
  type AnyCall = Call<Address>;
  type AnyRoute = (call: AnyCall) => unknown;
  const calls: { address: string; call: AnyCall }[] = [];
  const unexpected: string[] = [];
  onTestFinished(() => {
    expect(unexpected, "requests the fake backend has no route for").toEqual([]);
  });

  function find(request: Request) {
    const path = pathOf(request);
    const found = Object.entries(routes).flatMap(([address, route]) => {
      const [method, template = ""] = address.split(" ");
      const params = method === request.method ? match(template, path) : null;
      return params ? [{ address, route: route as AnyRoute, params }] : [];
    });
    // `/users/me` is not the User whose id is "me".
    return found.sort((a, b) => Object.keys(a.params).length - Object.keys(b.params).length)[0];
  }

  async function fetch(request: Request): Promise<Response> {
    const found = find(request);
    if (found === undefined) {
      unexpected.push(`${request.method} ${pathOf(request)}`);
      throw new TypeError("Failed to fetch");
    }
    const call = {
      path: found.params,
      query: new URL(request.url).searchParams,
      body: await readJson(request),
      bearer: /^Bearer (.+)$/.exec(request.headers.get("Authorization") ?? "")?.[1] ?? null,
      request,
    } as AnyCall;
    calls.push({ address: found.address, call });
    const reply = await found.route(call);
    if (reply instanceof Response) {
      return reply;
    }
    return reply === undefined ? new Response(null, { status: 204 }) : Response.json(reply);
  }

  return {
    fetch,
    /** The requests that reached this address, the first one first. */
    sent: <A extends Address>(address: A) =>
      calls.filter((each) => each.address === address).map((each) => each.call as Call<A>),
  };
}
