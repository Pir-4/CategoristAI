# CategoristAI

A personal finance backend: it ingests bank statements, categorises the transactions
with AI, and answers what the money was spent on and how much of it is left.

## Language

### Accounts

**Account**:
One bank product, in one currency, at one institution, carrying a single unbroken
balance chain of its own. A current account and each savings vault are separate
Accounts even when the bank exports them in the same file.
_Avoid_: wallet, statement, file

**Product**:
The bank's own name for the kind of container a statement row belongs to (`Current`,
`Savings`). One export may mix several Products; only the one belonging to the target
Account is imported.
_Avoid_: account type, sub-account

**Pocket**:
A savings container inside a bank account. A Pocket the bank exports separately is an
Account in its own right; a Pocket that only surfaces as the mirror side of a transfer
inside another Account's export is not modelled, because those movements are already
recorded on the Account the money came from.

### Money

**Balance**:
Derived, never stored: the Opening Balance plus the net effect of every Transaction
that moved money on that Account. Balances of Accounts in different currencies are
never added together.
_Avoid_: total, current balance

**Booked Balance**:
The Balance counting only money the bank has settled. This is the figure a statement's
own balance column shows.

**Available Balance**:
The Balance counting settled money together with pending card payments. This is the
figure the banking app shows; it and the Booked Balance differ legitimately.

**Opening Balance**:
The anchor a Balance is counted from — a Transaction of its own kind, dated where the
Account's known history begins. Needed only for an Account adopted mid-life; an Account
whose export covers its whole life starts from zero.
_Avoid_: initial balance, starting amount

**Reported Balance**:
The balance the bank itself printed beside a row of the statement. An observation, not
a calculation: recorded as it arrived, never recomputed, and used as the reference the
derived Balance is checked against.
_Avoid_: running balance, cached balance

**Balance Chain**:
An Account's Transactions in the order the bank booked them — the order its Reported
Balance follows from one row to the next. Not the order a statement file lists them in:
a row started early and completed late sits early in the file but late in the chain.
_Avoid_: history (for this meaning), ledger order

**Divergence**:
The first row of a Balance Chain at which the derived Balance and the Reported Balance
stop agreeing. It names the row to go and look at, rather than only the size of the gap.
_Avoid_: mismatch, error row

### Transactions

**Transaction**:
One movement of money on one Account, as the bank reported it or as the user entered it
by hand.

**Bank State**:
What the money actually did, according to the bank: settled, pending, or reverted. A
reverted Transaction never moved money and is excluded from every Balance.
_Avoid_: status (for this meaning)

**Status**:
Where a Transaction stands in our own pipeline — uncategorised, categorised, reviewed.
Says nothing about the money; a reverted Transaction can be categorised.
_Avoid_: state (for this meaning), pending (as a value of it)

**Internal Transfer**:
A movement between two Accounts the same user tracks, whoever legally owns them: a joint
account shared with a spouse is one of the user's Accounts. It appears once on each Account
and counts towards both Balances, but is never spending or income. Money sent to a person,
even a family member, is not internal unless it lands in a tracked Account.

**Category**:
A label the user defines to say what a Transaction's money went on, such as groceries or
rent. Categories are flat, with no parents or sub-categories, and a Transaction carries
at most one of them.
_Avoid_: group, tag, bucket

**Alias**:
A name under which other statements refer to an Account, such as the label a transfer
into it carries, or the person a joint account's export names as the sender. It is how
the other end of an Internal Transfer is recognised.

### Ingestion

**Upload Batch**:
One statement file's worth of Transactions, taken in as a single unit that is confirmed
or discarded whole. An Account holds at most one unconfirmed Batch at a time.

**Draft**:
A Batch that has not been confirmed yet. Its Transactions can be edited and count
towards the Balance shown for review, but not towards the Account's confirmed history.

**Reconciliation**:
The act, and the record, of confirming a Batch: the user compares the derived Balance
against both the Reported Balance and the figure in the banking app, and states that
this is what the Account was worth. The record keeps what each side said, including a
disagreement.
_Avoid_: check, verification, snapshot
