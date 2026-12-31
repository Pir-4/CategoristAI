# tests/ — working rules

`docs/testing.md` is the standard; this file routes you to the right part of
it and names what keeps the architecture from eroding. Read the standard's
section before acting on a row below. Anything that touches files under
`tests/test_data/` also follows `tests/test_data/AGENTS.md`.

## Where a change goes

| You are protecting… | Put it in | Read |
|---|---|---|
| how one CSV row parses (type, sign, state, money, date, refusal) | a case in the matching section of `tests/test_data/revolut_cases.py` | `tests/test_data/AGENTS.md`, §6 |
| a rule only a whole statement shows (order, ties, identical rows, chain, links) | a new golden scenario directory | `tests/test_data/AGENTS.md`, §5 |
| a balance rule (booked, available, divergence, chain order) | a case in `tests/test_data/balance_cases.py` | §2, §6 |
| a statistics rule (what a row adds up to, income, periods, a Spread Payment, what differs from usual) | a case in the module of `tests/test_data/` that owns it: `statistics_*_cases.py` or `period_cases.py`; a `test_statistics_*` in `tests/integration/` only for which money is read, with the `today` fixture | `tests/test_data/AGENTS.md`, §6 |
| routing, auth, serialisation, what is stored and read back, SQL agreeing with Python | one test in `tests/integration/` | §3, §4, §6 |
| what a page itself decides (what a choice sends, what shows after it, where the focus goes) | not here: a screen test in `frontend/src/` | §3, `frontend/AGENTS.md` |
| a bug that reached a user | a regression case named after the mistake | §2, §6 |

Unit first. An integration test earns its place only for wiring the unit
layer cannot see (§3). `tests/e2e/` stays absent until the Phase 4 smoke test.

## Invariants

Each of these was paid for; a change that breaks one is a design discussion
with the owner, not a refactor.

- **Layers stay honest.** A file in `tests/unit/` imports nothing that opens a
  database or the network, and uses no mocks; real model objects that are
  never saved are fine.
- **Isolation is rollback.** Every database test runs inside the `session`
  fixture's transaction; the suite holds no DELETE, TRUNCATE or `drop_all`.
  Every name the suite creates comes from `auto_test_name()` /
  `auto_test_login()` (`tests/helpers.py`).
- **Three homes, by kind.** Fixtures and hooks live in `conftest.py`;
  functions and types in `tests/helpers.py`; data in `tests/test_data/`.
  `grep -rn "from tests.conftest" tests/` returns nothing (§8).
- **One case table per rule, parametrized.** Grow an existing table before
  writing a new test function; a new function needs a behaviour no table
  holds (§2).
- **Tests read, the code computes.** Expected values come from the input
  (the bank's Balance column, the row as written), never from running the
  code under test and pasting its output.
- **Readable as a specification.** An integration test opens with a docstring
  naming what it protects, then Given/When/Then or numbered steps; a table
  case is its id plus its section comment (§6).
- **Assert behaviour.** Status codes, `ErrorCode`s, stored rows, returned
  values; never message text, never log lines (§7).

## Done

A test change is done when all of these hold, and the report says so:

1. `make check` is green.
2. For every new or changed case, you broke the code on purpose and the
   matching case went red — the report names the break and the case (§1).
3. Every gap you chose to leave is named in the report.
4. If the change alters a rule above or in `docs/testing.md`, the standard,
   this file and `.claude/agents/test-writer.md` say the same thing.
