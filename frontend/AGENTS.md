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
`make web-typecheck`, `make web-test` and `make web-build` each run the `pnpm`
script of the same name from `package.json`, the same command CI's `web` job
runs; `make check` runs them with the backend's gates.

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

`src/api/` is the one hand-written area between the app and the API, and the
app imports it through `src/api/index.ts` only: the `api` client (typed by path:
`api.GET("/api/v1/users/me")`), `unwrap`, which returns a call's data or throws
an `ApiError` carrying the backend's error envelope, the `session` and the
`queryClient`. Every API call goes through `api` and `unwrap`, inside a TanStack
Query `useQuery` or `useMutation`. A query is retried when it failed, never when
the backend refused it (4xx). Show a failure with `<ErrorText of={error} />`
(see "Languages"), never `error.message`: that one is English only.

The error envelope (`code`, `message`, `request_id`, `details`) is generated
like every other type: `Schemas["ErrorResponse"]`, declared by the backend as
every operation's `default` response. To react to one kind of refusal, branch
on `error.envelope?.code`: it is typed as the union of the backend's
`ErrorCode` values, so a renamed code fails the type check.

## The session

`src/api/session.ts` owns the session (ADR-0007, `docs/adr/`, local). The
refresh token is an httpOnly cookie the page never sees: the backend sets it,
the browser sends it to `/api/v1/auth/*`. The access token lives in the
session's memory and nowhere else: no screen reads, stores or sends it, and
no part of the session goes to `localStorage`. The `api` client attaches it.

- **Restore.** On start the app calls `session.restore()`: one refresh decides
  whether a session survives a reload. Until it answers the status is
  `restoring`, and the app must show a loader then, not a page. A backend that
  fails or cannot be reached ends it as `signedOut`.
- **Renewal.** A 401 whose envelope `code` is `token_expired` refreshes the
  access token and retries the request, once. Any other 401 is final.
  Concurrent expiries share one refresh: rotation deletes the presented refresh
  token, so a second refresh sent alongside would end the session. The auth
  endpoints use a client of their own, without the token or the renewal.
- **The end.** A refresh _refused_ with a 401, and `session.logOut()` whatever
  the backend answers, clear the token and the whole query cache. A refusal
  sets `signedOut`, and Log in remembers the page (`?next=`); Log out sets
  `loggedOut`, and Log in remembers nothing for the next person at the
  browser. A refresh that fails otherwise (a 502 during a restart) fails only
  its request: the session stays.
  `logOut` waits for a refresh in flight, so it revokes the cookie that refresh
  sets, and rejects only when the backend could not be reached (the cookie then
  survives); the local session is cleared either way.
- **Reading it.** `useSessionStatus()` is the one source for the route guards
  and the header. `session.logIn` / `session.signUp` throw an `ApiError` for
  the form to show. A form places it with `placeError` (`src/pages/
  formErrors.ts`): a 422's messages (`fieldErrors`) beside the fields it shows,
  anything else in its Alert.
- **Routes.** Every redirect is in `src/routes.tsx`, decided by the status
  alone: `SessionGate` shows the loader while `restoring`, `Protected` sends a
  User without a session to Log in, `PublicOnly` sends a signed-in one on to
  `nextPath(next)` (`src/nextPath.ts`: an in-app path, or `/`). Forms and
  buttons change the session, never the location. `/` leads to `/accounts`,
  the first page of the side navigation. A new protected screen is a child
  route of the `Shell` in `src/App.tsx`, and an entry in its `PAGES`
  (`src/Shell.tsx`) if it belongs in the navigation.

## UI

Reach for a Mantine component (https://mantine.dev/core/package/) before
writing markup or CSS of your own; the owner assembles screens from it and does
not maintain hand-written styling.

A page is a directory under `src/pages/` with its `queries.ts`: the feature's
queries and writes. A write invalidates everything it can change, another
feature's list included: `ACCOUNTS`, `BATCHES` when the type of a saved row can
move, as an Alias moves it, `TRANSFER_NAMES` when transfers come, go or turn
internal. One that changes the confirmed history calls `forgetConfirmed`, so no
page shows an old Balance or list. `LoadFailed` stands in for data a page could not load, and
`Paged` shows a long list a page at a time. Transactions have three tables, over shared cells
(`transactionCells.tsx`): `Entries`, what a figure of the Statistics is made of (below),
`HistoryTable`, an Account's by Purchase Day with its time
(`format.moment`), with the User's Category (`TransactionCategory`), Note
(`TransactionNote`) and the months it covers (`TransactionSpread`), and `StatementTable`, the rows of one file by the day the bank booked
them. What a row of the history offers is in `accounts/filing.ts`. Every change of a saved Transaction
goes through `useUpdateTransaction`: the history is long, so what was sent is taken from
the answer into the row instead of all of it being read again.

What is left to file is a list of an Account (`useLeftToFile`) and a number beside each
(`useLeftToFileCounts`); the backend has the one rule for both. Every write that can change
it calls `refreshLeftToFile` (`forgetConfirmed` does), which reads the numbers again
and never the list: a filed row keeps its place until the list is opened again. So that list is
read once each time it is shown, not on coming back to the window, and is not kept after.
Which of the two an Account's page shows is in its address (`leftToFileView.ts`).
A confirmed Draft leads there too (`StatementSaved`): it says at once that the statement is
saved, and asks only with a number read after the confirmation.
A row that need not be filed, from before the Account's Filing Start or reverted by the
bank, keeps its picker, which then shows a dash instead of asking to choose.

The Statistics page (`src/pages/statistics/`) shows what the backend computed, dates and
totals included, and adds nothing up. What the User chose to see is in its address
(`view.ts`) and is sent with every request of the page: what is switched off (`Hidden`, the
panel `Switches`) too, which a list the page reads elsewhere has to be narrowed by itself, as
`LeftToFile` is. Another period is a link made by `periodPath`, from a day the backend named
and with the other choices kept, so Back returns from it; a choice about the same period
replaces the address instead, through `choose`, once per click. A period and its columns are
named by `periodNames.ts`. Payments that cover several months are read "as paid" or, with
`spread` in the address, by their parts: that choice is there also when the page has nothing to
show, as there may be something only when it is spread. What a month is compared to (`MonthComparison`) is a query of its own, so
that its failure leaves the rest of the page. Both are under
`STATISTICS` (`refresh.ts`), the lists behind the figures are not (below): a write that can change a figure calls `refreshStatistics`,
which every write reaches through `refreshLeftToFile` except those of Categories and of the
order of Accounts, which call it themselves. Its table is the one that scrolls sideways on
a phone, with the names in place (`stickyName` in `src/pages/tables.ts`). A period opens on
its last column with data, on the edge of a column, as a figure half under the names reads
as a smaller one; the answer to a switch moves nothing.

Its charts (`charts/`, `@mantine/charts` over recharts) draw the figures the table has;
`PaceLines` alone has days of its own, so `MonthPace` has them in a table under it too, and says
in words what it comes to.
`charts/index.ts` is the one door to the library, which weighs half as much as the whole app:
`ChartFrame.tsx` alone imports it, lazily, so that no other screen loads it. A new chart is a
component in `charts/`, exported from both, and shown inside a `ChartFrame`, which stands in
for it until it is loaded and when it cannot be. The colours are in `colours.ts`: a group has a
hue, by its place in the User's order, and its Categories are shades of it. It is given all the
Categories, not only those shown, so that switching one off recolours nothing. recharts reads a
dot in a series' name as a path, so a series is named by an id and has its name as the `label`.
`react-is` is in `package.json` only as recharts' peer: it goes with the version of React.

A figure with something behind it is a `FigureButton` and opens `Entries`, the list of what it is
made of. That list has a key of its own (`STATISTICS_ENTRIES`) and is read once each time it is
opened, so a row filed there keeps its place while the figures are read again. The parts of a
payment are one row there: the backend adds them up, and the picker files the payment. `changeRows`
changes its rows where they stand, and `changeEntries` (`refresh.ts`) does it for a write to a split, whose
purchases no other list has.

A form that edits sends only what was changed in it: what it was opened with may be old by
now, and would take back a change made in another tab.

A choice in a row moves the focus to the next row with a picker, and at the end of a page
to the button of the next one (`usePickers`, `src/pages/accounts/`); `Paged` tells its list when a page was turned by keyboard.
On a touch screen the field is left instead: the next one would bring up the keyboard.
Under a figure of the Statistics that is only so where the money is not filed yet: elsewhere
one row is corrected and the focus stays. A row there says when its Category is no longer in
the figure (`hasInside`, `src/pages/statistics/cells.ts`).
A field that closes when its save is answered takes the focus only if the User is still
there.

`useCategories` (`src/pages/categories/queries.ts`) reads the archived Categories
too: a row filed under one still shows its name. What offers Categories to choose
from leaves out those that are not `is_active`. `CategoryPicker` beside it does that,
wherever a Category is chosen: it searches, clears and creates one of any Kind, and holds
no choice of its own. Wherever Categories are listed, `underGroups` puts them under their
Category Groups: one order everywhere, those in no group last.

The order of the Accounts, the Category Groups and the Categories in one is the User's, and
the backend's to keep: a page lists what it was given and sorts nothing itself.
`src/pages/arranging.tsx` holds what changing it takes: `useDragging`, and `MoveItems` for the
menu. Whatever dragging does, a menu does too (`MoveItems`, `MoveCategory`), for a keyboard
and a phone. Tests drag with `pickUp` (`src/testing/dragging.ts`).

A Drawer or a Modal about one row of a list is kept by `usePanel`; `ConfirmAction` is the
body of one that asks before it does something. One that opens over another shares a
`Drawer.Stack` with it, and both return the focus by hand (`Entries`, `SplitDrawer`).

A transfer sent to someone is split into purchases from its row (`TransactionSplit`, the
`SplitPanel` it opens in a `SplitDrawer`; `src/pages/reimbursements/`). On the screen it is a "split", in code a
Reimbursement. It is created by its first purchase and goes with its last one, which the
answer to deleting it tells and not the page: an empty one would keep the transfer from being
filed. Other transfers join it from any Account
(`SplitTransfers.tsx`): offered is what the backend says is left to file, and those chosen
before the first purchase are only sent with it. Whatever releases several transfers at once
asks first. A purchase is no Transaction, so its writes change
only the rows of the transfers (`changeRows`), the Reimbursements and the counts.

What can be changed on an Account at any time is offered twice, in the drawer (`AccountForm`)
and on its page (`AccountSettings.tsx`): both take the fields from `accountFields.tsx`.

Whatever changes an Account's Aliases goes through `useAliasChange`
(`src/pages/accounts/`), which ties together the preview of what that does to
saved transfers, the User's agreement and the save. `TransferNames` beside it
owns the order of the names offered as Aliases, and folds apart the Outside Names
(`OutsideButton` marks one).

A file's or an Account's name can be one long word: the page's root breaks it
(`overflowWrap: "anywhere"`), so a phone never scrolls it sideways. A table's
figures and headings opt out (`whole` in `src/pages/tables.ts`), and its other
columns fold into the first one below `WIDE`.

## Languages

The UI speaks English and Russian (`src/i18n/`). The choice is kept in
`localStorage`, on the device rather than on the User, because Log in needs it
before anyone signed in. Without one the browser's languages decide.

- **No text in a component.** It goes into `src/i18n/en.ts` and is read with
  `useMessages()`. `Messages` is that object's type, so a text missing from
  `ru.ts` fails `make web-typecheck`. A text with a value in it is a function.
- **A text kept in state is an element, not a string**: a form's `validate` and
  a notification use `<Message of={(m) => …} />`, a failure `<ErrorText>`. A
  string would stay in the language it was made in when the User switches.
- **The backend stays English.** A refusal is translated by its `code` (a text
  that names something from it is a function of its `details`), a 422
  by the rule it names (`type`, with the numbers in `ctx`), in `ru.ts` under
  `errors`. `<IssueText>` does the same for a statement row that was left out.
  Anything not listed there shows the backend's English text, and nothing
  fails: a new screen adds the codes and rules its requests can answer.
- **Money and dates** go through `useFormat()` (`src/i18n/format.ts`). A date the
  bank or the User gave is a calendar day with no time zone: never a local `Date`.
  Money stays the backend's text until it is shown; two amounts are subtracted
  with `subtract` (`src/pages/uploads/money.ts`), not as floats. One is entered in
  an `AmountInput` and sent as `readAmount` reads it: "279,21" and "1,234.56" as
  meant, and what could be two amounts refused in words. Mantine's `NumberInput`
  makes 27921 of the first.
- **Not translated:** what a bank or the User named (a Product, an Alias, an
  Account's name). The Russian words for the glossary's terms are at the top of
  `ru.ts`.

## Checking it in a browser

`.mcp.json` at the root declares Playwright MCP (open pages, click, screenshot)
and Chrome DevTools MCP (console, network). Both run headless, and a check done
any other way stays headless too: no window opens on the owner's screen. With
`make run` and `make web-dev` up, show a UI change working with a screenshot
and the network log rather than asserting it. Playwright writes its files to `.playwright-mcp/` at the root
(gitignored); screenshots go there too, by a relative file name.

## Tests

`make web-test` runs Vitest once (`pnpm test`; in `make check` and CI's `web`
job). Tests sit beside what they test and go through its public interface. The
standard is `docs/testing.md`: the fewest tests that catch a regression, each
proven by breaking the code on purpose. What to test through a screen, and what
not to, is in its §3.

Only `fetch` is replaced, because it is the network: `fakeBackend`
(`src/testing/backend.ts`) answers like the real backend and records what
reached it.

- A route is `"GET /uploads/{batch_id}"`, the path as the OpenAPI document writes
  it without `/api/v1`, and a function that returns the data, `undefined` for a
  204, or a `refusal(status, code)`. It is typed by the generated client.
  Keep what changes between requests in a variable the routes read.
- A request without a route fails the test, even when the page copes with it.
- `backend.sent("PATCH /transactions/{transaction_id}")` lists the requests to
  one address, with their `path`, `query`, `body` and `bearer`.

A screen is tested in the whole app (`src/pages/uploads/confirmDraft.test.tsx`):

- The file starts with `// @vitest-environment jsdom`; other tests need no DOM.
- `startApp(address, routes)` (`src/testing/app.tsx`) starts the app there as a
  signed-in User and returns the `user` who types and clicks, and the `backend`.
  Every test gets its own session, query cache and `localStorage`. Its `reload` starts
  the app again at the address the test has come to, as the browser's button does.
- Vary the Account, Transaction and Category of `src/testing/fixtures.ts`
  (`{ ...ACCOUNT, name: "Joint" }`), so that a new field of the API is added once.
- Find elements by role and visible English text, never by class or test id. An
  element that a width hides (`visibleFrom`) is there all the same, and so is
  the text of a closed dropdown: look for its `option`, not for text.
- jsdom draws nothing. `app.tsx` stands in for what Mantine asks of a browser,
  so a picker opens, searches and chooses by keyboard, and `document.activeElement`
  is the focus. Layout, a phone's width, scrolling and Russian are still checked
  in a browser.
