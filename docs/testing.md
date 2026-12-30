# Testing

Reference for writing tests in CategoristAI. Established in Phase 2; the CSV
ingestion suite (`backend/tests/unit/test_revolut_parser.py`, `backend/tests/integration/`) is the
worked example, but nothing here is specific to it.

**The governing constraint: the minimum number of tests that still catches a
regression.** A suite is not judged by coverage or count. It is judged by
whether breaking the code makes it go red, and by how quickly a human can read
it. Every test added past that point costs maintenance and buys nothing.

---

## 1. The only criterion that matters

**A test that does not fail when you break the code protects nothing.**

Before considering a suite finished, break the behaviour on purpose and confirm
the right test fails:

```
revert one guarantee  →  run the suite  →  exactly the profile test goes red
```

Do this for every non-trivial guarantee. It takes minutes and is the only way
to know the suite is real. When you restore the file, `touch` it: Python
trusts a cached `.pyc` whose source has the same size and modification second,
so a same-length mutant reverted within a second keeps running from the cache.
If a deliberate bug leaves everything green, either the test is asserting the
wrong thing or the behaviour is untested — find out which before moving on.

This is also how you find *gaps you accepted*: if breaking something produces
no failure and you decide that is fine, say so out loud and write it down.
Silent gaps rot; acknowledged ones are a decision.

---

## 2. How many tests

Start from behaviours, not from functions or lines.

- **One case per behaviour branch**, not per input value. Twenty different
  merchant names that all take the same code path are *one* case, not twenty.
  Two of them, if you want a sanity check on variety.
- **One case per past bug.** Every bug that reached you deserves exactly one
  regression case, named after the mistake, so it can never come back quietly.
- **If two tests always fail together, they are one test.**
- **Do not test the framework, the ORM, or the language.** A field that is just
  stored and returned needs no test.
- **Do not test what the type system already guarantees.**

Prefer **one parametrized function over N near-identical functions**. Twenty
cases in one `@pytest.mark.parametrize` read as a table of supported behaviour;
twenty copy-pasted functions read as noise and drift apart over time.

A good ratio to aim for: a handful of test *functions*, a few dozen *cases*.

---

## 3. Four layers, plus evals apart

The suite has the "trophy" shape: most cases in the unit layer, the wiring in the
integration layer (the backend's) and the screens (the frontend's), and one thin smoke
test on top.

**Unit — the bulk of the cases.** Pure logic: no database, no network, no
mocks. Most business logic can be tested this way if it is separated properly;
if it cannot, that is usually a design smell worth fixing rather than mocking
around. Statement-level behaviour belongs here too: `read_statement`
(`backend/app/services/statement_reader.py`) turns statement bytes into Transactions
without a database, `read_chain` (`backend/app/services/balance_calculator.py`) puts
them in Balance Chain order and reads it, and the upload flow goes through
the same two functions, so a unit test exercises the path production runs
(`backend/tests/unit/test_golden_statements.py`, `backend/tests/unit/test_statement_reader.py`).

**Integration — the wiring.** The real FastAPI app through the ASGI
transport, the real Postgres, isolated by rollback (§4), no mocks. Covers
what the unit layer cannot see: routing, auth, serialisation, what is stored
and read back, the SQL that must agree with the Python. One happy path per
flow and the failure modes a user will actually hit
(`backend/tests/integration/test_balance_flow.py`,
`backend/tests/integration/test_golden_household.py`).

**Screens — what the page itself decides.** The frontend's counterpart of the
integration layer: the whole app, its real routes, session and query cache, on
a fake network in jsdom. The test acts as a User and reads what the page says
(`frontend/src/pages/uploads/confirmDraft.test.tsx`; how, in
`frontend/AGENTS.md`).

- **Test through a screen** what no other side can catch: what a choice sends,
  what the page shows and where the focus or the User goes after it, what a
  refusal puts back.
- **Do not test through a screen** a rule the backend decides (its own test
  does), a component alone (that ties the test to how a page is cut up), logic
  that is a plain function (a unit test beside it), the wording of texts, or
  Mantine itself.
- **jsdom draws nothing**: layout, a phone's width and scrolling are checked by
  eye in a headless browser. The fake network shares only its types with the
  backend, so the two halves first meet there too.

**E2E — reserved for Phase 4, empty until then.** A Docker Compose smoke test
against the deployed stack on the Raspberry Pi. There is no `backend/tests/e2e/`
directory yet; create it with that test and for nothing else. A test that
drives the app in-process against the dev database is an integration test,
whatever it covers.

**LLM evaluations are a separate kind, not one more layer.** Phase 5's agent
is judged by evals: scored runs over a labelled dataset, tolerant of
non-determinism, run on demand rather than on every PR. They get their own
rules and their own home when Phase 5 builds them. Keep them out of the
layers above: a test in `backend/tests/` is deterministic and fails on one regression.

### Do not reach for mocks

A mock encodes your belief about a collaborator. When the collaborator changes,
the mock keeps passing and the suite lies to you. Use the real object whenever
it is cheap:

- Model instances that are never saved need no database.
- Pure functions need nothing at all.
- Prefer passing a small real object over patching an attribute.

Reserve test doubles for things that are genuinely unavailable or unsafe in a
test: outbound network calls, paid APIs, the clock, randomness.

---

## 4. Isolation: roll back, never delete

Tests run against the development database. **The suite must not contain a
single `DELETE`, `TRUNCATE`, or `drop_all`.** A cleanup routine with a wrong
`WHERE` clause destroys real data; a rollback cannot.

**There is deliberately no separate test database.** The rollback below is the
isolation mechanism, and a second database would only add a schema to keep in
sync while making the suite pass against a structure the application never
actually runs on. So do not add a `POSTGRES_TEST_DB`-style setting, and do not
read the absence of one as permission to clean up by deleting.

Each test runs inside a transaction that is rolled back at teardown, so nothing
it writes is ever committed:

```python
async with engine.connect() as connection:
    transaction = await connection.begin()
    session = AsyncSession(
        bind=connection, join_transaction_mode="create_savepoint"
    )
    app.dependency_overrides[get_session] = lambda: session
    yield session
    await transaction.rollback()
```

`join_transaction_mode="create_savepoint"` is what makes this work when the
code under test calls `commit()` itself: that commit closes a SAVEPOINT instead
of the outer transaction, which stays under the test's control.

Properties you get for free: no leftovers, no ordering dependencies between
tests, and a crash mid-test rolls back on its own.

**Second line of defence:** name everything the suite creates with a fixed,
searchable prefix (`auto_test_`). If isolation ever leaks, the origin of the
rows is obvious and one query finds them all.

---

## 5. Test data

### Derive it from reality, not imagination

Before writing cases, **analyse real production data** and count what actually
occurs: which types, which states, which combinations, which edge values.
Imagined test data tests imagined bugs. The real distribution tells you which
branches exist and which are hot.

Then add the cases reality does *not* contain but the code guards against —
past bugs, defensive limits — and mark them as such.

### One source of truth

Define cases once, as data, and use them everywhere: as parameters for unit
tests and as the source for any file or payload an integration test needs.

```python
@dataclass(frozen=True)
class Case:
    id: str                     # names the behaviour, shows up in pytest output
    payload: dict               # the raw input, exactly as the outside world sends it
    outcome: Literal[...]       # what should happen
    ...                         # expected values / error code
```

Expectations live next to their input, so an integration assertion is derived from the
same list rather than hand-copied — and the two can never drift.

### Anonymise

Test data derived from real data must survive being read by a stranger, and
being committed to a repository.

**Rule:** no real brand, city, employer, person, amount, or date may remain. If
a row can be tied to a specific individual by someone who knows them, it is not
anonymised. Watch especially for the combination — an occupation plus a city is
identifying even when neither alone is.

**Preserve the structure exactly**: quoting, separators, blank fields, encoding
quirks. The structure is what the parser has to survive; the values are not.

Keep generic terms that the logic actually depends on (product names a provider
gives every customer). Losing those would change what the test exercises.

### Golden statements

A **golden statement** is a whole bank export on disk, byte for byte as the
bank writes it, beside an `expected.toml` saying what it must read as: the
counters, the booked/available/reported figures, the booked-through date, the
first divergence, the count per transaction type. The figures come from the
statement itself (its Balance column and its rows), never from app code, so a
test compares the app with the bank rather than with itself. The schema is in
the docstring of `backend/tests/test_data/golden.py`, which also loads the cases.

They live in `backend/tests/test_data/golden/`, one directory per case:

- `household/` — four linked statements (personal, joint, savings vault,
  general vault) regenerated from the owner's private exports. Generated
  output: change it only by regenerating.
- every other directory — a narrow scenario, written by hand, one rule each
  (`same_second_tie/`, `corrupted_chain/`, `identical_savings_rows/`,
  `foreign_currency/`, `vault_export_into_current/`, `weekly_statement/`).

Rules:

- **Tests read golden files and never write them.** A file always means what
  it says.
- **A new case is a new directory**, with its own CSV and `expected.toml`.
  Extending an existing scenario changes what an existing test proves.
- **The bytes are part of the test.** CRLF, no BOM, decimal commas, `£` and
  thousands separators, `Sept`: `.gitattributes` marks the CSVs `-text` so git
  never rewrites them.
- Both layers check every case against the same `expected.toml`:
  `backend/tests/unit/test_golden_statements.py::test_a_golden_statement_reads_as_the_bank_wrote_it`
  through `read_statement` alone, and
  `backend/tests/integration/test_golden_household.py::test_the_golden_household_reads_through_the_app_as_the_bank_wrote_it`
  through upload, confirmation and the balance endpoint.

### Regenerating the household

`make golden` runs `backend/scripts/regenerate_golden.py` over
`backend/tests/test_data/private/` (gitignored) and writes `household/`. Rerun it when
the owner exports fresh statements or the bank's format changes. The script:

- keeps one row per unique combination (statement, Product, type, state,
  description shape, amount shape), every kind of cross-statement link, one
  same-second group, the negative-balance row, the Savings block first, and
  one identical-row group in a vault;
- prints only a coverage table of counts — never a row, value, name or file
  name — and on a crash only the exception type and line;
- refuses to write outside `backend/tests/test_data/golden/`, refuses if any original
  description, name or merchant survives, refuses if a chain does not close;
- is deterministic: a rerun on the same input gives no diff.

It has no tests of its own: the golden tests go red if it writes a chain that
does not close or counters that do not match.

### Anonymisation rules for golden statements

These are the general rules above, made concrete for bank statements. The
script applies them; anyone writing a scenario by hand follows them too.

- **Amounts are invented**, keeping their sign and their written form
  (decimal comma, whole number, `£`, thousands separator). Both sides of a
  linked transfer, and every row of an identical-row group, share one
  invented amount, so the link still matches across statements.
- **Dates move back by a secret number of days, and times of day by a secret
  number of seconds** (wrapping within the day). Every row moves by the same
  shift, so same-day links and same-second ties survive. The shift is
  generated from `secrets` on the first run and stored in
  `backend/tests/test_data/private/golden_offset.toml`, beside the private exports:
  it is never printed, never committed, and never opened or quoted by an
  agent. Without it the dates cannot be shifted back to the real ones from
  the repository.
- **People become** "Alex Example", "Sam Example", ...; **merchants become**
  "Example ..." names.
- **Revolut's generic labels stay** — "GBP Savings", "GBP General", "Pocket
  Withdrawal", "Exchanged to EUR". Every customer has them and the importer's
  logic depends on them.
- **Every Balance column is recomputed** so each chain closes.
- **The owner reviews the generated diff before it is committed.** The script
  catches the values it knows about; only the owner recognises the rest.
  An agent regenerates, reports the coverage table, and leaves the commit to
  the owner.

Two nets sit under the script. `backend/tests/unit/test_canary.py` scans every file
under `backend/tests/test_data/` (except `private/`) for terms on the owner's
gitignored list in `backend/tests/test_data/private/canary.txt`, and reports file and
line only, never the term; it skips when the list is absent.
`backend/tests/unit/test_real_statement.py` runs the real exports locally and skips on
CI; read its module docstring before touching it — it fails through
`pytest.fail` with row numbers and totals only, because a plain `assert` once
printed a real row.

---

## 6. Names and reading conventions

Test names are the specification. Read as a list, they should tell a newcomer
what the system guarantees:

```
card_payment_pending_is_kept
card_refund_pending_is_skipped
single_char_type_is_not_a_charge
deposit_without_amount_is_reported
```

Name the **behaviour and its expected outcome**, not the function under test.
`test_parse_row_2` tells you nothing when it fails at 2 a.m.

For regression cases, name the mistake. `single_char_type_is_not_a_charge`
records that a substring check once matched a single character — the name
carries the lesson.

### An integration test: docstring, then Given/When/Then

Every integration test opens with a docstring saying **what it protects** —
the guarantee, and for a regression the mistake it once was — then reads as
`# Given`, `# When`, `# Then` comments over the code. A reader follows the
test without opening the helpers.

```python
async def test_rows_booked_at_the_same_moment_keep_the_banks_order(...):
    """Regression: a tie in booking time was broken by start date.
    ...
    """
    # Given a statement with two rows booked in the same second.
    # When it is uploaded.
    # Then the chain closes: the bank's order was kept.
```

(`backend/tests/integration/test_balance_flow.py::test_rows_booked_at_the_same_moment_keep_the_banks_order`.)

A flow with several steps numbers them, keeping the Given/When/Then words
where they fit:
`backend/tests/integration/test_golden_household.py::test_the_golden_household_reads_through_the_app_as_the_bank_wrote_it`
(`# 1. Given ...`, `# 2. When ...`, `# 3. Then ...`, `# 4. And ...`), and
`backend/tests/integration/test_balance_flow.py::test_the_weekly_cycle_records_what_the_owner_corrected`
(`# 1. Upload.` ... `# 6. Read it back`).

### A table-driven unit case: its id and comment

A case in a table carries no docstring. It is described by its `id` (the
behaviour and outcome, as above) and by the one-line comment heading its
section, which says what the whole section protects. A case shows only what
differs from the default row and states one expectation. From
`backend/tests/test_data/revolut_cases.py`:

```python
# Classification: each Revolut type and sign lands on the right transaction
# type, and the merchant is cut out of the description.
_CLASSIFICATION: list[RevolutCase] = [
    RevolutCase(
        id="transfer_to_person_is_external",
        row=account_row(
            type_="Transfer", description="Transfer to Alice Example", amount="-150.00"
        ),
        expect=Parsed(TransactionType.EXTERNAL_TRANSFER, merchant="Alice Example"),
    ),
```

The expectation is one value: `Parsed(...)` with only the fields the case is
about, `Skipped(SkipReason...)`, or `Failed(ErrorCode...)`. A new case goes in
the section whose comment it fits (`backend/tests/unit/test_revolut_parser.py::test_account_row`
runs them all).

---

## 7. What to assert

**Assert behaviour, not implementation.** Assert the outcome a caller can
observe: the returned value, the stored row, the status code, the error code.

- **Error codes, not messages.** Messages are copy and will be reworded; a
  stable machine code is the contract.
- **Structure, not formatting.** Assert the parsed response, not a rendered
  string.
- **Include the identifiers a user needs.** If the contract promises to say
  *which* input failed, assert that the identifier is present and correct — it
  is part of the behaviour, not a detail.

**Logs are usually not behaviour** and asserting on them makes tests brittle.
The exception is a code path whose *entire purpose* is to record something —
there, the log is the behaviour, and skipping it leaves a real gap (see §1:
name the gap if you choose to accept it).

---

## 8. Where things live

The backend's layers of §3 have a directory each, and data beside them. The frontend's
tests, of a screen or of a plain function, sit beside the code they test
(`frontend/AGENTS.md`):

```
backend/
    tests/
        AGENTS.md           where a change goes, the invariants, when a change is done
        conftest.py         fixtures and pytest hooks only - never imported
        helpers.py          behaviour: functions and types the tests call
        test_data/          data: payloads, case tables, expected values
            AGENTS.md           the case models, golden and private-data rules
            golden.py           loader for the golden statements
            golden/             golden statements, one directory per case (§5)
                household/          generated by scripts/regenerate_golden.py
                <scenario>/         hand-written, one rule each
            private/            gitignored: real exports, the date offset, the canary list
        unit/               pure. No database, no network, no mocks
        integration/        the real app, the real database, rollback
    scripts/
        regenerate_golden.py    builds golden/household/ from private/ (make golden)
frontend/
    src/
        testing/            the fake network, and the whole app over it
        **/*.test.ts        plain functions and the session
        **/*.test.tsx       screens, through the whole app
```

`backend/tests/e2e/` does not exist until Phase 4 (§3).

### Never import from `conftest.py`

`from tests.conftest import DEFAULT_PASSWORD` is wrong, even though it works.

`conftest.py` is pytest's own file: pytest discovers and imports it by itself,
per directory, before collection. It is the one module in the suite that is
never imported by name. Importing it anyway causes real problems, not just
stylistic ones:

- **A second copy.** Pytest loads it under an internal module name; your
  `import` loads it again as `tests.conftest`. Module-level state - an engine,
  a cache, a counter - then exists twice, and the copy the fixtures use is not
  the copy the tests read.
- **Import order becomes load-bearing.** Constants defined next to fixtures get
  evaluated at a moment nothing in the suite controls.
- **The layers get tangled.** A unit test that imports `conftest` transitively
  imports the database engine and the FastAPI app - so "no database" stops
  being true for the whole file, and §3's split quietly stops holding.

So `conftest.py` contains **fixtures and hooks, nothing importable**. Anything
a test needs by name goes to one of the two modules next to it:

| Kind | Home | Examples |
|---|---|---|
| Behaviour - functions, dataclasses, builders | `backend/tests/helpers.py` | `auth_headers()`, `auto_test_login()`, `RegisteredUser` |
| Data - payloads, cases, expected values | `backend/tests/test_data/` | `USER_READ_FIELDS`, `DEFAULT_PASSWORD`, the Revolut case lists |

A fixture is then a thin wrapper: it takes the helper and the data and wires
them to pytest. The helper stays callable outside any fixture, which is what
makes it usable from a unit test that wants no fixtures at all.

The rule has a useful side effect: `grep -rn "from tests.conftest" backend/tests/` must
return nothing. If it returns a line, something importable has drifted back
into the fixture file.

---

## 9. Checklist

1. Analyse real data; list the distinct behaviours it contains.
2. Add one case per behaviour, one per past bug, one per defensive guard.
3. Merge them into as few parametrized functions as stay readable.
4. Unit layer first, without database or mocks; add integration only for wiring.
   A statement-level rule gets a golden scenario: a new directory, never an
   edit to an existing one.
5. Isolate with transaction rollback; never write a delete.
6. Anonymise anything derived from real data (§5); the owner reviews generated
   golden files before they are committed.
7. Name each case after the behaviour it protects. An integration test opens
   with a docstring and reads as Given/When/Then; a table case is its id plus
   its section comment.
8. Put helpers in `backend/tests/helpers.py` and data in `backend/tests/test_data/` - never
   import from `conftest.py`.
9. **Break the code and confirm the right test fails.** Write down any gap you
   decide to accept.
