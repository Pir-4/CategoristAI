"""No real name or merchant from the owner's statements reaches the repo.

The anonymisation of the golden statements is checked by the regeneration
script itself and by the owner's review. This is the last net under both: a
short list of real names and merchants, kept by the owner OUTSIDE the
repository, and a check that none of them appears in the test data.

The list lives in `tests/test_data/private/canary.txt` - gitignored, like the
statements beside it. One term per line, matched case-insensitively; blank
lines and lines starting with `#` are ignored. Without the file (CI, a fresh
clone) the check skips and says why.

Privacy, as in the real-statement test: a failure names the file, the line
and the line of the list that matched - never the term, so the report does not
itself leak what it caught.
"""

from pathlib import Path

import pytest

TEST_DATA = Path(__file__).resolve().parents[1] / "test_data"
PRIVATE = TEST_DATA / "private"
CANARY = PRIVATE / "canary.txt"


def _terms() -> list[tuple[int, str]]:
    """(line number in the list, term) - the number is what a failure
    reports instead of the term."""
    lines = CANARY.read_text(encoding="utf-8").splitlines()
    return [
        (number, line.strip().lower())
        for number, line in enumerate(lines, start=1)
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _test_data_files() -> list[Path]:
    """Every file of test data the repository carries: the private folder is
    gitignored, and caches are not data."""
    return sorted(
        path
        for path in TEST_DATA.rglob("*")
        if path.is_file()
        and PRIVATE not in path.parents
        and "__pycache__" not in path.parts
    )


@pytest.mark.skipif(
    not CANARY.is_file(),
    reason=(
        "no canary list: put real names and merchants, one per line, in "
        "tests/test_data/private/canary.txt to run this locally"
    ),
)
def test_no_real_name_or_merchant_is_in_the_test_data():
    __tracebackhide__ = True
    terms = _terms()
    hits = [
        f"{path.relative_to(TEST_DATA)}:{number} (list line {list_line})"
        for path in _test_data_files()
        for number, line in enumerate(
            path.read_text(encoding="utf-8", errors="replace").splitlines(),
            start=1,
        )
        for list_line, term in terms
        if term in line.lower()
    ]
    if hits:
        pytest.fail(f"{len(hits)} canary hits: " + ", ".join(hits[:20]))
