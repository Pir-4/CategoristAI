"""Golden statements: whole bank exports on disk, and what each reads as.

Every directory under `golden/` is one case. It holds one or more CSV files,
exactly as the bank writes them, and an `expected.toml` that says what each
file must read as: counters, figures, the first divergence, the count per
transaction type. The figures come from the file itself (its Balance column
and its rows), never from app code, so a test compares the app with the bank.

Two kinds of directory:
  * `household/` - four linked statements, regenerated from the owner's
    private exports by `scripts/regenerate_golden.py`. Never edit by hand.
  * every other directory - a narrow scenario, written by hand, one rule each.

Read, never written, by the tests. A new case is a new directory.

`expected.toml` schema (money is a string, read into Decimal):

    [accounts.<key>]            # one per Account the files are read into
    institution = "revolut"
    institution_acc_name = "..."
    aliases = ["..."]           # omitted: none (ADR-0004)
    product = "Current"         # or "Savings"
    currency = "GBP"

    [files."<name>.csv"]
    account = "<key>"           # which [accounts] entry the file goes into
    # Either a file-level error (and nothing else below)...
    error = "statement_currency_mismatch"
    # ...or what the file reads as:
    total = 5                   # every data row
    parsed = 4
    foreign_product = 1
    skipped = 0
    failed = 0
    booked = "990.00"
    available = "988.25"
    reported_booked = "990.00"  # omitted: the format prints no chain
    booked_through = 2026-02-03 # omitted: nothing booked
    divergence = { row = 3, difference = "5.00" }  # omitted: chain closes

    [files."<name>.csv".types]  # count per transaction type, zeros omitted
    expense = 2
"""

import codecs
import tomllib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.core import Currency, ErrorCode, Institution, TransactionType
from app.models import Account

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
HOUSEHOLD = "household"


@dataclass(frozen=True, slots=True)
class Divergence:
    row: int
    difference: Decimal


@dataclass(frozen=True, slots=True)
class Reading:
    """What one statement reads as. Compared whole, so a failure shows every
    field that moved, not just the first."""

    total: int
    parsed: int
    foreign_product: int
    skipped: int
    failed: int
    booked: Decimal
    available: Decimal
    reported_booked: Decimal | None
    booked_through: date | None
    divergence: Divergence | None
    types: dict[TransactionType, int]


@dataclass(frozen=True, slots=True)
class GoldenFile:
    case: str
    """The directory name - the scenario, or `household`."""

    name: str
    content: bytes
    account_key: str
    """Which `[accounts.<key>]` table the file goes into."""

    account: Account
    accounts: list[Account]
    """Every Account of the case: what makes a transfer internal."""

    error: ErrorCode | None
    expected: Reading | None

    @property
    def id(self) -> str:
        return f"{self.case}/{self.name}"

    @property
    def reading(self) -> Reading:
        """The expected reading of a file that is not refused outright."""
        if self.expected is None:
            raise ValueError(f"{self.id} expects an error, not a reading")
        return self.expected


def _account(spec: dict[str, Any]) -> Account:
    # Real and unsaved: the seam needs no database.
    return Account(
        name=f"auto_test_{spec['institution_acc_name']}",
        institution=Institution(spec["institution"]),
        institution_acc_name=spec["institution_acc_name"],
        aliases=spec.get("aliases", []),
        product=spec["product"],
        currency=Currency(spec["currency"]),
    )


def _money(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def _reading(spec: dict[str, Any]) -> Reading:
    divergence = spec.get("divergence")
    return Reading(
        total=spec["total"],
        parsed=spec["parsed"],
        foreign_product=spec["foreign_product"],
        skipped=spec["skipped"],
        failed=spec["failed"],
        booked=Decimal(spec["booked"]),
        available=Decimal(spec["available"]),
        reported_booked=_money(spec.get("reported_booked")),
        booked_through=spec.get("booked_through"),
        divergence=(
            None
            if divergence is None
            else Divergence(
                row=divergence["row"],
                difference=Decimal(divergence["difference"]),
            )
        ),
        types={
            TransactionType(name): count
            for name, count in spec.get("types", {}).items()
        },
    )


def _expected(case: str) -> dict[str, Any]:
    return tomllib.loads((GOLDEN_DIR / case / "expected.toml").read_text())


def account_tables(case: str) -> dict[str, dict[str, Any]]:
    """The case's `[accounts.<key>]` tables exactly as written: what an
    integration test sends to the create-account endpoint, field for field,
    so a field added to the table reaches the API without a test edit."""
    return _expected(case)["accounts"]


def _bank_bytes(path: Path) -> bytes:
    """The file's bytes, refused unless shaped like a bank export.

    A golden file saved by an editor with LF endings or a BOM would still
    parse, so nothing downstream would notice the export shape had been lost.
    """
    content = path.read_bytes()
    if content.startswith(codecs.BOM_UTF8) or content.count(
        b"\n"
    ) != content.count(b"\r\n"):
        raise ValueError(f"{path} is not CRLF without a BOM, as banks export")
    return content


def load_case(case: str) -> list[GoldenFile]:
    """Every file of one golden directory, ready to be read."""
    directory = GOLDEN_DIR / case
    expected = _expected(case)
    accounts = {
        key: _account(spec) for key, spec in expected["accounts"].items()
    }
    everyone = list(accounts.values())
    return [
        GoldenFile(
            case=case,
            name=name,
            content=_bank_bytes(directory / name),
            account_key=spec["account"],
            account=accounts[spec["account"]],
            accounts=everyone,
            error=ErrorCode(spec["error"]) if "error" in spec else None,
            expected=None if "error" in spec else _reading(spec),
        )
        for name, spec in expected["files"].items()
    ]


def golden_cases() -> list[str]:
    """Every golden directory present. The household is absent on a checkout
    that has not had it regenerated and committed yet; the scenarios never
    are."""
    return sorted(
        path.name
        for path in GOLDEN_DIR.iterdir()
        if (path / "expected.toml").is_file()
    )


def golden_files() -> list[GoldenFile]:
    return [file for case in golden_cases() for file in load_case(case)]


def golden_file(case: str, name: str) -> GoldenFile:
    return next(file for file in load_case(case) if file.name == name)
