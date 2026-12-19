"""Regenerate the golden household from the owner's private Revolut exports.

    uv run python scripts/regenerate_golden.py tests/test_data/private \\
        [tests/test_data/golden/household]

Reads the four private exports (personal, joint, savings vault, general
vault), keeps a small selection of their rows, anonymises it and writes four
CSVs plus `expected.toml` to the output directory, which must lie inside
`tests/test_data/golden/`. Deterministic: the same input gives the same bytes.

Privacy is the point of the design:
  * it prints only a coverage table of aggregate counts - never a row, a
    value, a name or a file name;
  * it refuses to write anywhere but the golden-statement directory;
  * before writing, it checks that no original description, name or
    merchant survives in the output, and refuses to write if one does.

Independent of the app on purpose: it parses the CSVs and classifies rows
itself, and `expected.toml` is computed from the files it has just written
(their Balance column and their rows). Built from the app's parser instead,
the golden test would compare the app with itself.

What it keeps, per the test-architecture spec:
  * one row per unique combination of statement, Product, type, state,
    description shape and amount shape;
  * one instance of every kind of cross-statement link, in each direction:
    personal<->joint, personal<->each vault, vault->personal->joint;
  * one same-second group of 3-5 rows, the negative-balance row, the
    Savings block (first in the personal export), one identical-row group
    in a vault, a row per vault whose shifted date falls in September
    (the export spells it `Sept`), and the first deposit of each vault.
How it anonymises:
  * amounts are invented, keeping sign and written form (decimal comma,
    whole number, pound sign, thousands separator); every row of a link,
    and every row of an identical group, gets the same invented amount;
  * dates move back by a secret number of days and times of day move by a
    secret number of seconds (wrapping within the day). Both live in
    `golden_offset.toml` in the private input directory, created there
    from `secrets` on the first run and never printed, so the shift cannot
    be undone from the repository. Every date moves by the same days, so
    links (same day on both statements) and same-second ties survive;
  * people become "Alex Example", "Sam Example", ...; merchants become
    "Example ..." names; Revolut's generic labels ("GBP Savings",
    "GBP General", "Pocket Withdrawal", "Exchanged to EUR") stay, because
    the importer's logic depends on them;
  * every Balance column is recomputed so each chain closes.
It has no tests of its own: the golden test fails if it writes a chain that
does not close or counters that do not match.
"""

import argparse
import csv
import hashlib
import io
import os
import random
import re
import secrets
import sys
import tomllib
import traceback
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GOLDEN_DIR = REPO / "tests" / "test_data" / "golden"
DEFAULT_OUTPUT = GOLDEN_DIR / "household"

# The secret shift lives beside the private exports, never in the repo.
OFFSET_FILE = "golden_offset.toml"

PERSONAL, JOINT = "personal", "joint"
SAVINGS_VAULT, GENERAL_VAULT = "savings_vault", "general_vault"
ROLES = (PERSONAL, JOINT, SAVINGS_VAULT, GENERAL_VAULT)
VAULT_LABELS = {SAVINGS_VAULT: "GBP Savings", GENERAL_VAULT: "GBP General"}

# What the household's Accounts are called. The vaults keep the bank's
# generic names, which personal-export transfers mention; the two current
# accounts get names no description contains and are recognised by their
# aliases instead (ACCOUNT_ALIASES).
ACCOUNT_NAMES = {
    PERSONAL: "auto_test_personal",
    JOINT: "auto_test_joint",
    SAVINGS_VAULT: "GBP Savings",
    GENERAL_VAULT: "GBP General",
}
CURRENT, SAVINGS = "Current", "Savings"

ACCOUNT_HEADER = [
    "Type",
    "Product",
    "Started Date",
    "Completed Date",
    "Description",
    "Amount",
    "Fee",
    "Currency",
    "State",
    "Balance",
]
SAVING_HEADER = ["Date", "Description", "Money out", "Money in", "Balance"]
SAVING_OPERATIONS = ("Deposit", "Withdrawal", "Gross Interest")

PEOPLE = [
    "Sam Example",
    "Jordan Example",
    "Taylor Example",
    "Casey Example",
    "Morgan Example",
    "Riley Example",
    "Drew Example",
    "Jamie Example",
    "Robin Example",
    "Charlie Example",
    "Quinn Example",
    "Avery Example",
]
OWNER = "Alex Example"
JOINT_LABEL = "Joint Example"

# The names other statements use for an Account (ADR-0004): the joint export
# names the personal account by its owner, the personal export names the
# joint account by its label. A transfer to the spouse stays external.
ACCOUNT_ALIASES = {PERSONAL: (OWNER,), JOINT: (JOINT_LABEL,)}
COMPANIES = [
    "Example Payroll Ltd",
    "Example Services Ltd",
    "Example Holdings Ltd",
    "Example Trading Ltd",
]
MERCHANTS = [
    "Example Cafe",
    "Example Grocer",
    "Example Bakery",
    "Example Transit",
    "Example Books",
    "Example Pharmacy",
    "Example Streaming",
    "Example Hardware",
    "Example Cinema",
    "Example Florist",
    "Example Market",
    "Example Gym",
    "Example Hotel",
    "Example Airline",
    "Example Taxi",
    "Example Pub",
    "Example Bistro",
    "Example Garden Centre",
    "Example Electronics",
    "Example Pet Shop",
    "Example Outfitters",
    "Example Toy Shop",
    "Example Butcher",
    "Example Launderette",
    "Example Museum",
]

POCKET = re.compile(r"^(To pocket )(.+)( from )(.+)$")
NAMED = re.compile(
    r"^(Transfer to |Transfer from |Payment from |To |From )(.+)$",
    re.IGNORECASE,
)
EXCHANGE = re.compile(r"^Exchanged to [A-Z]{3}$")
GENERIC_NAME = re.compile(r"^[A-Z]{3}( Savings| General)?$")
COMPANY = re.compile(
    r"\b(LTD|LIMITED|PLC|INC|LLP|LLC|GMBH|CORP)\b|&", re.IGNORECASE
)
DECIMAL_COMMA = re.compile(r"^-?\d+,\d{1,2}$")


class Refused(Exception):
    """A reason not to write anything. Its message carries counts only."""


# --- Reading ---------------------------------------------------------------


@dataclass
class Source:
    role: str
    raw: bytes
    header: list[str]
    rows: list[dict[str, str]]
    saving: bool

    @property
    def crlf(self) -> bool:
        return b"\r\n" in self.raw

    @property
    def bom(self) -> bool:
        return self.raw.startswith(b"\xef\xbb\xbf")

    @property
    def quote_all(self) -> bool:
        return self.raw.lstrip(b"\xef\xbb\xbf").startswith(b'"')

    @property
    def general(self) -> bool:
        """Written by a spreadsheet's "general" number format: whole numbers
        without decimals, trailing zeros dropped ("12,5")."""
        if self.saving:
            return False
        return any(
            _decimals(row[column]) in (0, 1)
            for row in self.rows
            for column in ("Amount", "Balance")
            if row[column]
        )


def _decode(raw: bytes) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    header = list(reader.fieldnames or [])
    return header, [{k: (v or "") for k, v in row.items()} for row in reader]


def read_sources(input_dir: Path) -> dict[str, Source]:
    accounts: list[Source] = []
    vaults: list[Source] = []
    for path in sorted(input_dir.glob("*.csv")):
        raw = path.read_bytes()
        header, rows = _decode(raw)
        if set(ACCOUNT_HEADER) <= set(header):
            accounts.append(Source("", raw, header, rows, saving=False))
        elif set(SAVING_HEADER) <= set(header):
            vaults.append(Source("", raw, header, rows, saving=True))
    if len(accounts) != 2 or len(vaults) != 2:
        raise Refused(
            "expected 2 account-format and 2 savings-format exports, "
            f"found {len(accounts)} and {len(vaults)}"
        )

    with_block = [
        s for s in accounts if any(r["Product"] == SAVINGS for r in s.rows)
    ]
    if len(with_block) != 1:
        raise Refused(
            f"{len(with_block)} account exports carry a Savings block, "
            "expected exactly 1 (the personal one)"
        )
    personal = with_block[0]
    joint = next(s for s in accounts if s is not personal)
    personal.role, joint.role = PERSONAL, JOINT
    sources = {PERSONAL: personal, JOINT: joint}
    sources.update(_assign_vaults(personal, vaults))
    return sources


def _assign_vaults(personal: Source, vaults: list[Source]) -> dict[str, Source]:
    """Which vault is which, told by the personal transfers that name them
    and mirror their rows. Falls back to size (the general vault is the
    busier one) when the names decide nothing."""

    def score(vault: Source, label: str) -> int:
        named = [
            r
            for r in personal.rows
            if r["Product"] == CURRENT and label in r["Description"]
        ]
        index = Counter((saving_date(r), saving_amount(r)) for r in vault.rows)
        return sum(
            1 for r in named if index[(account_day(r), -money(r["Amount"]))] > 0
        )

    first, second = vaults
    straight = score(first, "GBP Savings") + score(second, "GBP General")
    swapped = score(first, "GBP General") + score(second, "GBP Savings")
    if straight == swapped:
        STATS["vault roles told by"] = "size"
        swap = len(first.rows) > len(second.rows)
    else:
        STATS["vault roles told by"] = "link labels"
        swap = swapped > straight
    savings, general = (second, first) if swap else (first, second)
    savings.role, general.role = SAVINGS_VAULT, GENERAL_VAULT
    return {SAVINGS_VAULT: savings, GENERAL_VAULT: general}


# --- Values ----------------------------------------------------------------


def money(value: str) -> Decimal:
    value = value.strip()
    if DECIMAL_COMMA.match(value):
        value = value.replace(",", ".")
    return Decimal(value) if value else Decimal(0)


def saving_money(value: str) -> Decimal:
    cleaned = re.sub(r"[^\d.]", "", value)
    return Decimal(cleaned) if cleaned else Decimal(0)


def saving_amount(row: dict[str, str]) -> Decimal:
    return saving_money(row["Money in"]) - saving_money(row["Money out"])


def _decimals(value: str) -> int:
    match = re.search(r"[.,](\d+)$", value.strip())
    return len(match.group(1)) if match else 0


def _timestamp(value: str) -> datetime | None:
    if not value:
        return None
    value = re.sub(r" (\d):", r" 0\1:", value)
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def booked_at(row: dict[str, str]) -> datetime:
    """When the bank booked an account row: Completed Date, falling back to
    Started Date for a row that never completed."""
    stamp = _timestamp(row["Completed Date"]) or _timestamp(row["Started Date"])
    assert stamp is not None
    return stamp


def account_day(row: dict[str, str]) -> date:
    return booked_at(row).date()


def saving_date(row: dict[str, str]) -> date:
    return datetime.strptime(
        re.sub(r"\bSept\b", "Sep", row["Date"]), "%d %b %Y"
    ).date()


@dataclass(frozen=True)
class Shift:
    """Back by `days`, and the time of day on by `seconds`, modulo a day.

    Wrapping the time within its day keeps every calendar date moved by
    exactly `days`: two rows on the same day - the two ends of a transfer -
    stay on the same day, whichever statement they are in.
    """

    days: int
    seconds: int

    def stamp(self, value: datetime) -> datetime:
        clock = (value.hour * 3600 + value.minute * 60 + value.second) % 86400
        clock = (clock + self.seconds) % 86400
        day = value.date() - timedelta(days=self.days)
        return datetime.combine(day, datetime.min.time()) + timedelta(
            seconds=clock
        )

    def day(self, value: date) -> date:
        return value - timedelta(days=self.days)


SHIFT = Shift(0, 0)
"""Replaced by the secret shift in `main` before anything is selected."""


def load_shift(input_dir: Path) -> Shift:
    """The secret shift, created on the first run. Never printed."""
    path = input_dir / OFFSET_FILE
    if not path.is_file():
        days = seconds = 0
        # Not round, so no calendar pattern hints at it.
        while days % 7 == 0 or days % 10 == 0:
            days = 1000 + secrets.randbelow(3000)
        while seconds % 60 == 0:
            seconds = secrets.randbelow(86400)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as file:
            file.write(
                "# Secret date shift of the golden household. Never commit,\n"
                "# never share: it turns golden dates back into real ones.\n"
                f"days = {days}\nseconds = {seconds}\n"
            )
    values = tomllib.loads(path.read_text())
    return Shift(days=int(values["days"]), seconds=int(values["seconds"]))


def shifted_at(row: dict[str, str]) -> datetime:
    return SHIFT.stamp(booked_at(row))


def shift_account_date(value: str) -> str:
    if not value:
        return value
    stamp = _timestamp(value)
    assert stamp is not None
    moved = SHIFT.stamp(stamp)
    hour = (
        f"{moved.hour:02d}" if re.search(r" \d\d:", value) else str(moved.hour)
    )
    return f"{moved:%Y-%m-%d} {hour}:{moved:%M:%S}"


def shift_saving_date(value: str) -> str:
    moved = SHIFT.day(saving_date({"Date": value}))
    month = "Sept" if moved.month == 9 else f"{moved:%b}"
    return f"{moved.day} {month} {moved.year}"


def write_money(value: Decimal, like: str, general: bool) -> str:
    """`value` spelled the way `like` was: decimal mark, and either the
    spreadsheet's minimal decimals or the bank's fixed two."""
    mark = "," if "," in like else "."
    if general:
        text = f"{value.normalize():f}" if value else "0"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
    else:
        text = f"{value:.2f}"
    return text.replace(".", mark)


def write_saving_money(value: Decimal, like: str) -> str:
    symbol = "£" if like.startswith("£") else ""
    return f"{symbol}{value:,.2f}"


# --- Rows ------------------------------------------------------------------


@dataclass
class Row:
    source: Source
    index: int
    data: dict[str, str]
    out: dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> tuple[int, int]:
        return (ROLES.index(self.source.role), self.index)

    @property
    def saving(self) -> bool:
        return self.source.saving

    @property
    def source_rows(self) -> list[dict[str, str]]:
        return self.source.rows

    @property
    def amount(self) -> Decimal:
        if self.saving:
            return saving_amount(self.data)
        return money(self.data["Amount"])

    @property
    def amount_text(self) -> str:
        if not self.saving:
            return self.data["Amount"]
        return self.data["Money in"] or self.data["Money out"]

    @property
    def precision(self) -> int | None:
        """The decimals the written form demands, where the file's format
        makes them visible (general format); None where any will do."""
        if self.source.general:
            return _decimals(self.data["Amount"])
        return None


def description_shape(row: Row) -> str:
    text = row.data["Description"]
    if row.saving:
        return text if text in SAVING_OPERATIONS else "other"
    if text == "Pocket Withdrawal":
        return "pocket withdrawal"
    if POCKET.match(text):
        return "to pocket"
    if EXCHANGE.match(text):
        return "exchanged to"
    named = NAMED.match(text)
    if named:
        name = named.group(2)
        kind = "generic" if GENERIC_NAME.match(name) else "name"
        return f"{named.group(1).strip().lower()} {kind}"
    return "free text"


def amount_shape(row: Row) -> str:
    sign = "+" if row.amount > 0 else "-" if row.amount < 0 else "0"
    text = row.amount_text
    if row.saving:
        form = "thousands" if "," in text else "plain"
        return f"{sign} {form}"
    if _decimals(text) == 0:
        form = "whole"
    else:
        form = "decimal comma" if "," in text else "decimal point"
    fee = " +fee" if money(row.data["Fee"]) else ""
    return f"{sign} {form}{fee}"


def combination(row: Row) -> tuple[str, str, str, str, str, str]:
    if row.saving:
        return (row.source.role, "-", "-", "-", *_shapes(row))
    return (
        row.source.role,
        row.data["Product"],
        row.data["Type"],
        row.data["State"] or "(blank)",
        *_shapes(row),
    )


def _shapes(row: Row) -> tuple[str, str]:
    return description_shape(row), amount_shape(row)


# --- Selection -------------------------------------------------------------

STATS: dict[str, object] = {}


class Selection:
    def __init__(self, sources: dict[str, Source]):
        self.rows = {
            role: [Row(s, i, data) for i, data in enumerate(s.rows)]
            for role, s in sources.items()
        }
        self.chosen: set[tuple[int, int]] = set()
        self.parent: dict[tuple[int, int], tuple[int, int]] = {}

    def pick(self, *rows: Row) -> None:
        for row in rows:
            self.chosen.add(row.key)

    def tie(self, *rows: Row) -> None:
        """These rows must carry one invented amount."""
        self.pick(*rows)
        roots = [self._root(row.key) for row in rows]
        for root in roots[1:]:
            self.parent[root] = roots[0]

    def _root(self, key: tuple[int, int]) -> tuple[int, int]:
        while self.parent.get(key, key) != key:
            key = self.parent[key]
        return key

    def groups(self) -> list[list[Row]]:
        members: dict[tuple[int, int], list[Row]] = defaultdict(list)
        for row in self.selected():
            members[self._root(row.key)].append(row)
        return [sorted(m, key=lambda r: r.key) for m in members.values()]

    def selected(self, role: str | None = None) -> list[Row]:
        roles = ROLES if role is None else (role,)
        return [
            row for r in roles for row in self.rows[r] if row.key in self.chosen
        ]


def current(rows: Iterable[Row]) -> list[Row]:
    return [r for r in rows if r.data["Product"] == CURRENT]


def _mirror(
    left: list[Row], right: list[Row], left_day, right_day, right_amount
) -> list[tuple[Row, Row]]:
    """Pair rows across two statements: same day, opposite amount, each
    row used once, earliest first."""
    index: dict[tuple[date, Decimal], list[Row]] = defaultdict(list)
    for row in right:
        index[(right_day(row), right_amount(row))].append(row)
    pairs = []
    for row in left:
        candidates = index.get((left_day(row), -row.amount))
        if candidates:
            pairs.append((row, candidates.pop(0)))
    return pairs


def select(selection: Selection) -> dict[str, list[tuple[Row, ...]]]:
    rows = selection.rows
    personal = current(rows[PERSONAL])
    joint = current(rows[JOINT])
    transfers = [r for r in personal if r.data["Type"] == "Transfer"]

    # One row per combination, the first the file has.
    seen: dict[tuple, int] = Counter()
    for role in ROLES:
        for row in rows[role]:
            combo = combination(row)
            if not seen[combo]:
                selection.pick(row)
            seen[combo] += 1
    STATS["combinations"] = seen

    # Links, one per kind and direction.
    to_joint = _mirror(
        transfers,
        [r for r in joint if r.data["Type"] == "Transfer"],
        lambda r: account_day(r.data),
        lambda r: account_day(r.data),
        lambda r: r.amount,
    )
    links: dict[str, list[tuple[Row, ...]]] = {
        "personal -> joint": [p for p in to_joint if p[0].amount < 0],
        "joint -> personal": [p for p in to_joint if p[0].amount > 0],
    }
    vault_links: dict[str, list[tuple[Row, Row]]] = {}
    for vault in (GENERAL_VAULT, SAVINGS_VAULT):
        pairs = _mirror(
            transfers,
            rows[vault],
            lambda r: account_day(r.data),
            lambda r: saving_date(r.data),
            lambda r: r.amount,
        )
        vault_links[vault] = pairs
        links[f"personal -> {vault}"] = [p for p in pairs if p[0].amount < 0]
        links[f"{vault} -> personal"] = [p for p in pairs if p[0].amount > 0]

    # vault -> personal -> joint: a withdrawal passed straight on, the same
    # day and the same amount.
    outgoing = {p[0].key: p for p in links["personal -> joint"]}
    by_day = defaultdict(list)
    for row in personal:
        if row.key in outgoing:
            by_day[(account_day(row.data), -row.amount)].append(row)
    for vault in (GENERAL_VAULT, SAVINGS_VAULT):
        chains: list[tuple[Row, ...]] = []
        for into_personal, from_vault in vault_links[vault]:
            if into_personal.amount <= 0:
                continue
            day = account_day(into_personal.data)
            onward = [
                r
                for r in by_day.get((day, into_personal.amount), [])
                if r.index > into_personal.index
            ]
            if onward:
                joint_row = outgoing[onward[0].key][1]
                chains.append((from_vault, into_personal, onward[0], joint_row))
        links[f"{vault} -> personal -> joint"] = chains

    for found in links.values():
        if found:
            selection.tie(*found[0])
    STATS["links"] = {kind: len(found) for kind, found in links.items()}

    # One same-second group of 3-5 rows, the biggest the file has.
    stamps: dict[str, list[Row]] = defaultdict(list)
    for row in personal:
        if row.data["Completed Date"]:
            stamps[row.data["Completed Date"]].append(row)
    groups = sorted(
        (g for g in stamps.values() if 3 <= len(g) <= 5),
        key=lambda g: (-len(g), g[0].index),
    )
    STATS["largest tie"] = max((len(g) for g in stamps.values()), default=0)
    if groups:
        selection.pick(*groups[0])
    STATS["tie selected"] = len(groups[0]) if groups else 0

    # The negative balance.
    negative = [
        r
        for r in personal
        if r.data["State"] == "COMPLETED"
        and r.data["Balance"]
        and money(r.data["Balance"]) < 0
    ]
    STATS["negative rows in source"] = len(negative)
    if negative:
        selection.pick(negative[0])
    STATS["negative row"] = negative[0] if negative else None

    # An identical-row group in a vault, the general one if it has any.
    STATS["identical groups"] = {}
    picked_identical = 0
    for vault in (GENERAL_VAULT, SAVINGS_VAULT):
        same: dict[tuple, list[Row]] = defaultdict(list)
        for row in rows[vault]:
            data = row.data
            identity = (data["Date"], data["Description"], row.amount)
            same[identity].append(row)
        repeated = [g for g in same.values() if len(g) > 1]
        STATS["identical groups"][vault] = len(repeated)
        if repeated and not picked_identical:
            group = sorted(repeated, key=lambda g: (-len(g), g[0].index))[0]
            selection.tie(*group)
            picked_identical = len(group)
    STATS["identical selected"] = picked_identical

    # A `Sept` and the first deposit of each vault (it opens the balance).
    for vault in (GENERAL_VAULT, SAVINGS_VAULT):
        sept = [
            r for r in rows[vault] if SHIFT.day(saving_date(r.data)).month == 9
        ]
        if sept:
            selection.pick(sept[0])
        deposits = [
            r for r in rows[vault] if r.data["Description"] == "Deposit"
        ]
        if deposits:
            first = chronological(deposits)[0]
            selection.pick(first)
            STATS[f"first deposit {vault}"] = first.key
    return links


# --- Amounts ---------------------------------------------------------------


def _rng(row: Row, purpose: str) -> random.Random:
    seed = hashlib.sha256(f"{row.key}:{purpose}".encode()).digest()
    return random.Random(seed)


def _fit(cents: int, precision: int) -> int:
    """The nearest value at or above `cents` whose last visible decimal is
    not zero, so the general format writes exactly `precision` decimals."""
    unit = {0: 100, 1: 10, 2: 1}[precision]
    cents = -(-cents // unit) * unit
    while (cents // unit) % 10 == 0:
        cents += unit
    return cents


def _range(row: Row) -> tuple[int, int]:
    """Invented magnitude bounds, in pounds, for a group led by `row`."""
    amount = row.amount
    if row.saving:
        text = row.amount_text
        thousands = "," in text
        operation = row.data["Description"]
        if operation == "Gross Interest":
            return (0, 9)
        if amount > 0:
            if row.key == STATS.get(f"first deposit {row.source.role}"):
                return (5000, 9000) if thousands else (950, 999)
            return (1000, 4000) if thousands else (100, 900)
        return (1000, 2000) if thousands else (5, 60)
    if row.data["Product"] != CURRENT:
        return (10, 500)
    transfer = row.data["Type"] == "Transfer"
    if amount > 0:
        return (50, 400) if transfer else (800, 2500)
    return (20, 300) if transfer else (1, 120)


def invent(group: list[Row]) -> Decimal:
    lead = group[0]
    precision = _precision(group)
    low, high = _range(lead)
    rng = _rng(lead, "amount")
    cents = rng.randint(max(low * 100, 1), high * 100 + 99)
    return Decimal(_fit(cents, precision)) / 100


def assign_amounts(selection: Selection) -> dict[tuple[int, int], Decimal]:
    """Magnitudes per selected row; zero stays zero."""
    magnitude: dict[tuple[int, int], Decimal] = {}
    for group in selection.groups():
        value = invent(group)
        for row in group:
            magnitude[row.key] = value if row.amount else Decimal(0)
    return magnitude


def chain_order(rows: list[Row]) -> list[Row]:
    """The order the bank booked an account statement's rows in: booking
    time, ties as the file writes them - the order its Balance follows."""
    return sorted(rows, key=lambda r: (shifted_at(r.data), r.index))


def chronological(rows: list[Row]) -> list[Row]:
    """A vault statement's rows oldest first, whichever way its file runs:
    the order its own Balance column follows."""
    if not rows:
        return rows
    every = [saving_date(data) for data in rows[0].source_rows]
    newest_first = len(every) > 1 and every[0] > every[-1]
    return list(reversed(rows)) if newest_first else list(rows)


def _precision(group: list[Row]) -> int:
    return next((r.precision for r in group if r.precision is not None), 2)


def floor_at_zero(
    selection: Selection,
    magnitude: dict[tuple[int, int], Decimal],
    chain: list[Row],
    label: str,
) -> None:
    """Keep an invented balance at or above zero, as the real one is.

    A selection can keep money going out whose money coming in it left
    out, so the chain's first incoming row is raised to cover it - and with
    it every row it is linked to, so both sides of a link still agree.
    """
    counted = [r for r in chain if r.saving or r.data["State"] == "COMPLETED"]
    running = lowest = Decimal(0)
    lowest_at = -1
    for position, row in enumerate(counted):
        running += _signed(row, magnitude) - _fee(row)
        if running < lowest:
            lowest, lowest_at = running, position
    if lowest >= 0:
        return
    lead = next((r for r in counted if r.amount > 0), None)
    if lead is None or counted.index(lead) > lowest_at:
        raise Refused(f"{label}: money goes out before any comes in")
    group = next(g for g in selection.groups() if lead in g)
    margin = _rng(lead, "floor").randint(50, 300)
    wanted = int((magnitude[lead.key] - lowest + margin) * 100)
    value = Decimal(_fit(wanted, _precision(group))) / 100
    for member in group:
        magnitude[member.key] = value


def make_negative(
    selection: Selection, magnitude: dict[tuple[int, int], Decimal]
) -> None:
    """Give the negative-balance row an amount that takes the invented
    chain below zero, as the real one went."""
    row = STATS.get("negative row")
    if not isinstance(row, Row) or row.amount >= 0:
        return
    running = Decimal(0)
    for other in chain_order(current(selection.selected(PERSONAL))):
        if other is row or other.key == row.key:
            break
        if other.data["State"] == "COMPLETED":
            running += _signed(other, magnitude) - _fee(other)
    if running - magnitude[row.key] < 0:
        return
    rng = _rng(row, "negative")
    wanted = int((running + rng.randint(5, 80)) * 100)
    value = Decimal(_fit(wanted, row.precision or 2)) / 100
    group = next(g for g in selection.groups() if row in g)
    for member in group:
        magnitude[member.key] = value


def _signed(row: Row, magnitude: dict[tuple[int, int], Decimal]) -> Decimal:
    value = magnitude[row.key]
    return -value if row.amount < 0 else value


FEES: dict[tuple[int, int], Decimal] = {}


def _fee(row: Row) -> Decimal:
    if row.saving:
        return Decimal(0)
    if row.key not in FEES:
        original = money(row.data["Fee"])
        if not original:
            FEES[row.key] = Decimal(0)
        else:
            precision = _decimals(row.data["Fee"]) if row.source.general else 2
            cents = _rng(row, "fee").randint(10, 500)
            FEES[row.key] = Decimal(_fit(cents, precision)) / 100
    return FEES[row.key]


# --- Descriptions ----------------------------------------------------------


class Names:
    """One invented name per original name, the same in every statement."""

    def __init__(self, selection: Selection, links: dict) -> None:
        self.people: dict[str, str] = {}
        self.merchants: dict[str, str] = {}
        self.companies: dict[str, str] = {}
        rows = [r for role in ROLES for r in selection.rows[role]]
        mentioned = Counter(
            name for r in rows if (name := _person(r)) is not None
        )
        # Roles from the personal -> joint links: the label the personal
        # export gives the joint account, and the person the joint export
        # names as the sender.
        pairs = links["personal -> joint"]
        label = Counter(n for p, _ in pairs if (n := _person(p)) is not None)
        sender = Counter(n for _, j in pairs if (n := _person(j)) is not None)
        for counter, invented in ((label, JOINT_LABEL), (sender, OWNER)):
            free = [n for n, _ in counter.most_common() if n not in self.people]
            if free:
                self.people[free[0]] = invented
        pool = iter(PEOPLE)
        for name, _ in sorted(mentioned.items(), key=lambda i: (-i[1], i[0])):
            if name not in self.people and not COMPANY.search(name):
                self.people[name] = next(pool, f"Person {len(self.people)}")

    def person(self, name: str) -> str:
        if GENERIC_NAME.match(name):
            return name
        if name in self.people:
            return self.people[name]
        return self._pooled(self.companies, name, COMPANIES, "Company")

    def merchant(self, text: str) -> str:
        return self._pooled(self.merchants, text, MERCHANTS, "Example Shop")

    @staticmethod
    def _pooled(seen: dict[str, str], key: str, pool: list[str], spare: str):
        if key not in seen:
            n = len(seen)
            seen[key] = pool[n] if n < len(pool) else f"{spare} {n + 1:02d}"
        return seen[key]

    def originals(self) -> set[str]:
        return {*self.people, *self.merchants, *self.companies}


def _person(row: Row) -> str | None:
    if row.saving:
        return None
    named = NAMED.match(row.data["Description"])
    if named is None or POCKET.match(row.data["Description"]):
        return None
    name = named.group(2)
    return None if GENERIC_NAME.match(name) else name


def anonymise_description(row: Row, names: Names) -> str:
    text = row.data["Description"]
    if row.saving:
        return text if text in SAVING_OPERATIONS else "Unknown Operation"
    if text == "Pocket Withdrawal" or EXCHANGE.match(text):
        return text
    pocket = POCKET.match(text)
    if pocket:
        to, sep = pocket.group(1), pocket.group(3)
        a, b = (
            n if GENERIC_NAME.match(n) else "Example Pocket"
            for n in (pocket.group(2), pocket.group(4))
        )
        return f"{to}{a}{sep}{b}"
    named = NAMED.match(text)
    if named:
        return f"{named.group(1)}{names.person(named.group(2))}"
    return names.merchant(text)


# --- Writing ---------------------------------------------------------------


def build(selection: Selection, names: Names) -> None:
    magnitude = assign_amounts(selection)
    # Vaults first: their amounts are shared with the personal export.
    for role in (SAVINGS_VAULT, GENERAL_VAULT):
        rows = chronological(selection.selected(role))
        floor_at_zero(selection, magnitude, rows, role)
    floor_at_zero(
        selection, magnitude, chain_order(selection.selected(JOINT)), JOINT
    )
    block = [
        r for r in selection.selected(PERSONAL) if r.data["Product"] == SAVINGS
    ]
    floor_at_zero(selection, magnitude, chain_order(block), "savings block")
    make_negative(selection, magnitude)

    for role in (PERSONAL, JOINT):
        rows = selection.selected(role)
        general = selection.rows[role][0].source.general
        for row in rows:
            data = row.data
            out = dict(data)
            out["Started Date"] = shift_account_date(data["Started Date"])
            out["Completed Date"] = shift_account_date(data["Completed Date"])
            out["Description"] = anonymise_description(row, names)
            amount = _signed(row, magnitude)
            out["Amount"] = write_money(amount, data["Amount"], general)
            fee = _fee(row)
            if fee:
                out["Fee"] = write_money(fee, data["Fee"], general)
            row.out = out
        for product in {r.data["Product"] for r in rows}:
            running = Decimal(0)
            chain = chain_order(
                [r for r in rows if r.data["Product"] == product]
            )
            for row in chain:
                if row.data["State"] == "COMPLETED":
                    running += _signed(row, magnitude) - _fee(row)
                if row.data["Balance"]:
                    row.out["Balance"] = write_money(
                        running, row.data["Balance"], general
                    )

    for role in (SAVINGS_VAULT, GENERAL_VAULT):
        running = Decimal(0)
        for row in chronological(selection.selected(role)):
            data = row.data
            value = magnitude[row.key]
            running += _signed(row, magnitude)
            out = dict(data)
            out["Date"] = shift_saving_date(data["Date"])
            out["Description"] = anonymise_description(row, names)
            for column in ("Money in", "Money out"):
                if data[column]:
                    out[column] = write_saving_money(value, data[column])
            out["Balance"] = write_saving_money(running, data["Balance"])
            row.out = out


def render(source: Source, rows: list[Row]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=source.header,
        lineterminator="\r\n" if source.crlf else "\n",
        quoting=csv.QUOTE_ALL if source.quote_all else csv.QUOTE_MINIMAL,
    )
    writer.writeheader()
    writer.writerows(row.out for row in rows)
    text = buffer.getvalue().encode()
    return (b"\xef\xbb\xbf" + text) if source.bom else text


def check_no_leak(selection: Selection, names: Names) -> None:
    """Refuse to write if anything identifying survived anonymisation."""
    originals = {
        r.data["Description"]
        for role in ROLES
        for r in selection.rows[role]
        if not r.saving
    }
    keep = {
        "Pocket Withdrawal",
        *(d for d in originals if EXCHANGE.match(d)),
        *(d for d in originals if _all_generic_pocket(d)),
        *(d for d in originals if NAMED.match(d) and _person_free(d)),
    }
    secrets = {o for o in (originals - keep) | names.originals() if len(o) > 3}
    leaks = 0
    for row in selection.selected():
        cells = " | ".join(row.out.values()).lower()
        leaks += sum(1 for secret in secrets if secret.lower() in cells)
    if leaks:
        raise Refused(f"{leaks} original values survived anonymisation")


def _all_generic_pocket(text: str) -> bool:
    pocket = POCKET.match(text)
    return bool(
        pocket
        and GENERIC_NAME.match(pocket.group(2))
        and GENERIC_NAME.match(pocket.group(4))
    )


def _person_free(text: str) -> bool:
    named = NAMED.match(text)
    return bool(named and GENERIC_NAME.match(named.group(2)))


# --- Expected --------------------------------------------------------------


def classify(role: str, row: dict[str, str]) -> str:
    """The app's rule, restated: a transfer naming another Account, by its
    name or an alias, is internal; the file's own Account is never the
    other end."""
    if row["Type"] == "Transfer":
        names = [
            name
            for other in ROLES
            if other != role
            for name in (ACCOUNT_NAMES[other], *ACCOUNT_ALIASES.get(other, ()))
        ]
        internal = any(name in row["Description"] for name in names)
        return "internal_transfer" if internal else "external_transfer"
    if row["Type"] == "Charge":
        return "expense"
    if row["Type"] in ("Card Refund", "Card Chargeback", "Chargeback Reversal"):
        return "refund"
    amount = money(row["Amount"])
    if amount > 0:
        return "income"
    if amount < 0:
        return "expense"
    return "failed"


OUTCOMES = ("parsed", "foreign_product", "skipped", "failed")


@dataclass
class Expected:
    """What one written file reads as - the schema of `expected.toml`."""

    total: int
    outcomes: Counter[str] = field(default_factory=Counter)
    types: Counter[str] = field(default_factory=Counter)
    booked: Decimal = Decimal(0)
    available: Decimal = Decimal(0)
    reported_booked: Decimal | None = None
    booked_through: date | None = None

    def book(self, day: date) -> None:
        self.booked_through = max(self.booked_through or day, day)


def expected_for(role: str, content: bytes) -> Expected:
    """What the file just written reads as, from its own columns. Refuses
    a chain that does not close: the golden test would only fail later."""
    _, rows = _decode(content)
    expected = Expected(total=len(rows))
    if role in (SAVINGS_VAULT, GENERAL_VAULT):
        for row in rows:
            operation = row["Description"]
            if operation not in SAVING_OPERATIONS:
                expected.outcomes["failed"] += 1
                continue
            expected.outcomes["parsed"] += 1
            interest = operation == "Gross Interest"
            expected.types["interest" if interest else "internal_transfer"] += 1
            expected.booked += saving_amount(row)
            expected.available += saving_amount(row)
            expected.book(saving_date(row))
        return expected

    chain: list[tuple[datetime, int, dict[str, str]]] = []
    for index, row in enumerate(rows):
        outcome, kind = _outcome(role, row)
        expected.outcomes[outcome] += 1
        if outcome == "parsed":
            expected.types[kind] += 1
            chain.append((booked_at(row), index, row))
    running = Decimal(0)
    for _, _, row in sorted(chain, key=lambda c: (c[0], c[1])):
        effect = money(row["Amount"]) - money(row["Fee"])
        if row["State"] in ("COMPLETED", "PENDING"):
            expected.available += effect
        if row["State"] != "COMPLETED":
            continue
        expected.booked += effect
        expected.book(booked_at(row).date())
        running += effect
        if row["Balance"]:
            expected.reported_booked = money(row["Balance"])
            if expected.reported_booked != running:
                raise Refused(f"the {role} chain does not close")
    if expected.reported_booked != expected.booked:
        raise Refused(f"the {role} chain does not end on its booked figure")
    return expected


def _outcome(role: str, row: dict[str, str]) -> tuple[str, str]:
    """What becomes of an account row, and its type if it is parsed."""
    if row["Product"] != CURRENT:
        return "foreign_product", ""
    state, kind = row["State"], classify(role, row)
    if state == "PENDING" and row["Type"] == "Card Refund":
        return "skipped", ""
    known = state in ("COMPLETED", "REVERTED") or (
        state == "PENDING" and row["Type"] == "Card Payment"
    )
    if not known or kind == "failed":
        return "failed", ""
    return "parsed", kind


def _toml_strings(values: tuple[str, ...]) -> str:
    return "[" + ", ".join(f'"{value}"' for value in values) + "]"


def render_toml(currency: str, files: dict[str, Expected]) -> str:
    lines = [
        "# The golden household: four linked statements shaped like the",
        "# owner's real exports, anonymised. GENERATED by",
        "# scripts/regenerate_golden.py from the private exports - do not",
        "# edit by hand; regenerate. Figures are read from the CSVs below",
        "# (their Balance column and rows), never from app code. The",
        "# current accounts' aliases make transfers between them internal.",
        "",
    ]
    products = {
        PERSONAL: CURRENT,
        JOINT: CURRENT,
        SAVINGS_VAULT: SAVINGS,
        GENERAL_VAULT: SAVINGS,
    }
    for role in ROLES:
        lines += [
            f"[accounts.{role}]",
            'institution = "revolut"',
            f'institution_acc_name = "{ACCOUNT_NAMES[role]}"',
            *(
                [f"aliases = {_toml_strings(ACCOUNT_ALIASES[role])}"]
                if role in ACCOUNT_ALIASES
                else []
            ),
            f'product = "{products[role]}"',
            f'currency = "{currency}"',
            "",
        ]
    for role in ROLES:
        file = files[role]
        lines += [f'[files."{role}.csv"]', f'account = "{role}"']
        lines.append(f"total = {file.total}")
        lines += [f"{name} = {file.outcomes[name]}" for name in OUTCOMES]
        lines.append(f'booked = "{file.booked}"')
        lines.append(f'available = "{file.available}"')
        if file.reported_booked is not None:
            lines.append(f'reported_booked = "{file.reported_booked}"')
        if file.booked_through is not None:
            lines.append(f"booked_through = {file.booked_through}")
        lines += ["", f'[files."{role}.csv".types]']
        lines += [f"{k} = {n}" for k, n in sorted(file.types.items())]
        lines.append("")
    return "\n".join(lines)


# --- Coverage --------------------------------------------------------------


def print_coverage(selection: Selection, written: dict[str, int]) -> None:
    combos = STATS["combinations"]
    assert isinstance(combos, Counter)
    columns = ("statement", "product", "type", "state", "description", "amount")
    table = [(*c, str(n)) for c, n in sorted(combos.items())]
    widths = [
        max(len(r[i]) for r in [(*columns, "source rows"), *table])
        for i in range(len(columns) + 1)
    ]
    header = (*columns, "source rows")
    print("  ".join(h.ljust(w) for h, w in zip(header, widths, strict=True)))
    for line in table:
        print("  ".join(v.ljust(w) for v, w in zip(line, widths, strict=True)))
    print()
    links = STATS["links"]
    assert isinstance(links, dict)
    for kind, count in links.items():
        print(f"link {kind}: {count} in source, {min(count, 1)} kept")
    print(
        f"same-second groups: largest {STATS['largest tie']}, "
        f"kept one of {STATS['tie selected']}"
    )
    print(
        f"negative-balance rows: {STATS['negative rows in source']} in source"
    )
    identical = STATS["identical groups"]
    assert isinstance(identical, dict)
    for vault, count in identical.items():
        print(f"identical-row groups in {vault}: {count}")
    print(f"identical-row group kept: {STATS['identical selected']} rows")
    print(f"vault roles told by: {STATS['vault roles told by']}")
    personal = selection.selected(PERSONAL)
    first = bool(personal) and personal[0].data["Product"] == SAVINGS
    print(f"savings block first: {first}")
    for role in (SAVINGS_VAULT, GENERAL_VAULT):
        sept = any("Sept" in r.out["Date"] for r in selection.selected(role))
        print(f"Sept kept in {role}: {sept}")
    negative = sum(
        1
        for r in current(personal)
        if r.out.get("Balance") and money(r.out["Balance"]) < 0
    )
    print(f"negative balances written in personal: {negative}")
    for role in ROLES:
        print(f"rows written to {role}.csv: {written[role]}")


# --- Main ------------------------------------------------------------------


def output_dir(argument: str | None) -> Path:
    path = Path(argument).resolve() if argument else DEFAULT_OUTPUT
    if not path.is_relative_to(GOLDEN_DIR) or path == GOLDEN_DIR:
        raise Refused(
            "the output must be a directory inside tests/test_data/golden/"
        )
    return path


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", help="directory of the private exports")
    parser.add_argument("output", nargs="?", help="golden directory to write")
    args = parser.parse_args(argv)
    try:
        output = output_dir(args.output)
        global SHIFT
        SHIFT = load_shift(Path(args.input))
        sources = read_sources(Path(args.input))
        selection = Selection(sources)
        links = select(selection)
        names = Names(selection, links)
        build(selection, names)
        check_no_leak(selection, names)
        for vault in (SAVINGS_VAULT, GENERAL_VAULT):
            if not any(
                "Sept" in r.out["Date"] for r in selection.selected(vault)
            ):
                raise Refused(f"no `Sept` date survives in {vault}")

        currency = next(
            r["Currency"]
            for r in sources[PERSONAL].rows
            if r["Product"] == CURRENT
        )
        contents = {
            role: render(sources[role], selection.selected(role))
            for role in ROLES
        }
        expected = {
            role: expected_for(role, content)
            for role, content in contents.items()
        }
    except Refused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1

    output.mkdir(parents=True, exist_ok=True)
    for role, content in contents.items():
        (output / f"{role}.csv").write_bytes(content)
    (output / "expected.toml").write_text(render_toml(currency, expected))
    print_coverage(selection, {r: len(selection.selected(r)) for r in ROLES})
    return 0


def guarded(argv: list[str]) -> int:
    """A crash reports its type and line only. An exception's message can
    carry the value that broke it - a date, an amount, a description - and
    this script must never print one."""
    try:
        return main(argv)
    except Exception as crash:
        frame = traceback.extract_tb(crash.__traceback__)[-1]
        print(
            f"crashed: {type(crash).__name__} at line {frame.lineno} "
            f"in {frame.name}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(guarded(sys.argv[1:]))
