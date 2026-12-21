# frontend/ — the Web UI

A standalone pnpm project: Vite, React, strict TypeScript, Mantine, React
Router, TanStack Query. A single-page app built to static files, served on the
same origin as the API (ADR-0006, `docs/adr/`, local). The root `AGENTS.md`
(working agreement, security, roadmap) applies here too.

**Paths in this file are relative to `frontend/`**; `backend/…`, `docs/…`,
`.scratch/` and the `Makefile` are at the repository root.

## Running it

Every command runs from the root through Make (`make help`): `make web-dev`
serves the app on http://localhost:5173 and forwards `/api` to the backend
(`make run`, port 8000), so both must be up. `make web-lint`, `make web-fix`,
`make web-typecheck` and `make web-build` each run the `pnpm` script of the
same name from `package.json`, the same command CI's `web` job runs; `make
check` runs them with the backend's gates.

Versions are pinned: Node exactly in `.nvmrc` (CI installs that one; `engines`
accepts any 22 from 22.22, which React Router needs), pnpm in `packageManager`
(pnpm switches itself to it). pnpm stays on 10: pnpm 12 ships a native binary
that an older pnpm cannot switch to. TypeScript stays on 5: `openapi-typescript`
supports nothing later. Install with `make web-install` (frozen lock); a new
dependency is `pnpm add --save-exact <pkg>` inside `frontend/`, lock committed.

## The API client

The backend's Pydantic schemas are the contract. `src/api/generated/` holds the
OpenAPI document exported from the app and the types `openapi-typescript` makes
from it; both are generated, committed and read-only. To change an API shape,
change the backend schema and run `make client`; commit what it regenerates.
`make client-check` (in `make check` and CI) fails when the committed client
differs from what the backend generates. After a schema change, `make
web-typecheck` names every screen that read the old shape.

`src/api/client.ts` is the one hand-written module between the app and the API:
the `api` client (typed by path: `api.GET("/api/v1/users/me")`), the bearer
token, and `unwrap`, which returns a call's data or throws an `ApiError` carrying
the backend's error envelope. Every API call goes through `api` and `unwrap`,
inside a TanStack Query `useQuery` or `useMutation`. Show `error.message` to the
user: it is the backend's own message.

The error envelope (`code`, `message`, `request_id`, `details`) is generated
like every other type: `Schemas["ErrorResponse"]`, declared by the backend as
every operation's `default` response. To react to one kind of refusal, branch
on `error.envelope?.code`: it is typed as the union of the backend's
`ErrorCode` values, so a renamed code fails the type check.

The access token lives in memory only, until the login branch decides where it
belongs: a page reload logs out, by design.

## UI

Reach for a Mantine component (https://mantine.dev/core/package/) before
writing markup or CSS of your own; the owner assembles screens from it and does
not maintain hand-written styling. User-facing text is in English.

## Checking it in a browser

`.mcp.json` at the root declares Playwright MCP (open pages, click, screenshot)
and Chrome DevTools MCP (console, network). With `make run` and `make web-dev`
up, show a UI change working with a screenshot and the network log rather than
asserting it. Playwright writes its files to `.playwright-mcp/` at the root
(gitignored); screenshots go there too, by a relative file name.

There are no automated frontend tests yet: they arrive with the first real
frontend logic.
