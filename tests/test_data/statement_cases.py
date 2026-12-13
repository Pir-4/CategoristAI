"""Statement-level fixtures for the statement-reading seam.

The statements themselves are golden scenarios (`tests/test_data/golden/`):
read, never written, by the tests. What a scenario cannot say in its
`expected.toml` - the exact chain order - is stated here, beside it.
"""

from tests.test_data.golden import golden_file

# Savings exports carry no time of day, so the same date, description and
# amount can genuinely repeat - real data has groups up to three deep. Only
# the occurrence counter keeps such rows apart in the identity key.
REPEATED_SAVING = golden_file("identical_savings_rows", "statement.csv")

# A week in the order the bank exports it, which is not the order it booked
# it in. Row 1 was started first but booked last, so it ends the chain. Rows
# 3 and 4 were booked in the same second and row 4 was *started* earlier -
# the joint statement's shape, where breaking the tie by start date swapped
# the pair and the divergence report named a row with nothing wrong with it.
TIED_BOOKING = golden_file("same_second_tie", "statement.csv")
TIED_BOOKING_CHAIN = [2, 3, 4, 1]
"""Row numbers of TIED_BOOKING, in the order the bank booked them."""
