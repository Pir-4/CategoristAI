# CategoristAI

A personal finance backend: it ingests bank statements, categorises the transactions
with AI, and answers what the money was spent on and how much of it is left.

## Language

### People

**User**:
A person who signs in with a login of their own. Every Account and Category belongs to
exactly one User, and no User sees another User's data.
_Avoid_: account (for this meaning), profile, member

### Accounts

**Account**:
One bank product, in one currency, at one institution, carrying a single unbroken
balance chain of its own. A current account and each savings vault are separate
Accounts even when the bank exports them in the same file. Its name is the user's own
label: free to choose and change, not necessarily unique, and never used to recognise the
Account in a statement; an Alias does that. An Account no longer in use is
closed, not deleted: it leaves the everyday list, keeps its history, is still recognised as
the other end of an Internal Transfer, and can be reopened. Only an Account holding no
imported Transactions can be deleted, together with its Opening Balance: that is how one
created by mistake is undone.
_Avoid_: wallet, statement, file

**Product**:
The bank's own name for the kind of container a statement row belongs to (`Current`,
`Savings`). One export may mix several Products; only the one belonging to the target
Account is imported. An export that never holds that Product, such as a vault's own
statement sent to a current account, is refused whole.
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
reverted Transaction never moved money and is excluded from every Balance. Pending is the
only state that changes: once the Upload Batch of a later statement that settles or reverts
the payment is confirmed, the same Transaction takes the new state, and the name the bank
has for it by then. The user may say that a Missing Payment was cancelled; should the bank
book it after all, the bank is right.
_Avoid_: status (for this meaning)

**Missing Payment**:
A pending Transaction that a later statement covers the day of and does not have. The Draft
asks the user what became of it: it is another Transaction, the bank cancelled it, or it is
still pending. The answer is carried out when the Draft is confirmed.
_Avoid_: lost payment, duplicate

**Purchase Day**:
The day the user made the payment, which is the day their banking app shows. The bank
books a card payment up to a few days later, sometimes in the next month. What the money
went on is always told by the Purchase Day; a Balance is counted by the day of booking.
_Avoid_: transaction date, start date, completed date

**Status**:
Where a Transaction stands in our own pipeline — uncategorised, categorised, reviewed.
Says nothing about the money; a reverted Transaction can be categorised.
_Avoid_: state (for this meaning), pending (as a value of it)

**Internal Transfer**:
A movement between two Accounts the same user tracks, whoever legally owns them: a joint
account shared with a spouse is one of the user's Accounts. It appears once on each Account
and counts towards both Balances, but is never spending or income. Money sent to a person,
even a family member, is not internal unless it lands in a tracked Account.

**Refund**:
Money a merchant gives back for an earlier purchase, including a chargeback the bank
forces through, and the reversal of such a chargeback. It is spending undone, not income:
filed under the purchase's Category, it reduces that Category's total.
_Avoid_: income (for this meaning), return

**Currency Exchange**:
Moving money between the balances of different currencies at the same bank. It is an
external transfer, filed in a Category like any spending, until the balance in the other
currency is tracked as an Account of its own; from that Account's first day on, it is an
Internal Transfer.
_Avoid_: conversion (that word is reserved for restating amounts in another currency)

**Category**:
A label the user defines to say what a Transaction's money went on, such as groceries or
rent. A Category has no sub-categories, may belong to one Category Group, and a Transaction
carries at most one Category. Only money that crosses the edge of the tracked Accounts is
categorised: spending, income and external transfers, in either direction. Internal
Transfers, Opening Balances and interest never are. A Category's total is the signed
sum of what it holds, so a refund or a friend paying back their half reduces the
spending it sits beside. A Category is never deleted, only archived: it stops being
offered, and everything already filed under it stays there. A name is unique per user
regardless of case and surrounding spaces, archived Categories included.
_Avoid_: group (that word means a Category Group), tag, bucket

**Category Kind**:
What the money in a Category is to the user: spending, income or savings. Every Category
has exactly one. Savings is money put aside where no tracked Account holds it, such as at a
broker, and money taken back from there: filed in one Category in both directions, it is
neither spending nor income, and the Category's total is what was put aside. The Kind, not
the bank's wording or the direction of the money, decides whether it counts as income.
_Avoid_: category type, transaction type (for this meaning)

**Spread Payment**:
A Transaction the user has said pays for several months, such as a year's rent paid at
once. Statistics can show it either in full on its Purchase Day, or in equal parts over the
months it covers. It stays one Transaction, and no Balance changes. One made before the
Filing Start is left out in full, but its parts that fall after that day do count.
_Avoid_: instalment, amortisation, split

**Net Income**:
Income less spending over a period, the interest of the user's Accounts counted as income.
Money put into savings Categories comes out of it and does not reduce it; when more was put
aside than remained, the rest came from money the user already had. Money without a
Category is in neither side, so while there is any Net Income is provisional.
_Avoid_: remainder (that is what a Reimbursement still has to account for), balance, profit

**Savings Rate**:
Net Income as a share of the income of the same period.

**Typical Month**:
The median of the full months since the Filing Start, for one Category or for all of them.
A month in which nothing was spent counts as zero. The current month never counts, nor
does the month that is compared: it would be compared with itself in part.
There is none until three other months are full: covered to their last day by the statements of
every Account that is counted, with nothing left to file.
_Avoid_: average month, plan

**Filing Start**:
The day, set on each Account, from which the user files its Transactions under Categories.
One whose Purchase Day is earlier is not asked about and not counted as left to file; it
stays in the history and can still be filed by hand. Moving the day changes no
Transaction. An Account without one is filed from the beginning. Statistics count an
Account's Transactions from the same day: an earlier one is left out even when it has a
Category. The one exception is a Spread Payment.
_Avoid_: cut-off, opening date

**Category Group**:
A heading the user puts several Categories under, such as "Essential" over groceries and
transport. There is one level of them: a group holds Categories, never other groups. A
Category is in one group or in none, and groups of income Categories are no different
from the rest. A Transaction is filed under a Category, never under a group. Deleting a
group leaves its Categories, and everything filed under them, without a group. The user
puts the groups, and the Categories within each, in an order of their own.
_Avoid_: parent category, category type

**Note**:
The user's own words on a Transaction, saying what the bank cannot know: that this visit
to a supermarket was lunch in town and not the weekly shop. It changes no figure and is
never taken from a statement.
_Avoid_: description (that is the bank's text), comment, tag

**Reimbursement**:
One or more outgoing external transfers by which the user pays someone back, in one sum,
for purchases that person made with their own money, together with those purchases. The
transfers are settled as a whole, not one by one: a transfer that fell short and a second
one that made up the difference belong to the same Reimbursement. It is settled when its
purchases add up to its transfers; until then the difference is uncategorised money.
Purchases may never add up to more than the transfers.
On the page the action, and only the action, is called "Split".
_Avoid_: split (for the thing), compensation

**Reimbursed Purchase**:
One purchase inside a Reimbursement: what was bought, for how much, on what day, in which
Category, and optionally where. It is not a Transaction: it moved no money on any tracked
Account and never touches a Balance, but it counts in Category totals on its own date,
which the user chooses. The transfers that paid for it carry no Category of their own.
_Avoid_: virtual transaction, virtual expense, split line

**Alias**:
A name under which other statements refer to an Account, such as the label a transfer
into it carries, or the person a joint account's export names as the sender. It is how
the other end of an Internal Transfer is recognised. An Account has as many as its bank
uses for it, or none. How a bank spells them is that bank's own convention. An Alias
holds for every Transaction whenever it was imported, so it does not matter whether the
Account or the statement naming it came first.
_Avoid_: institution account name, bank name (for this meaning)

**Outside Name**:
A name transfers carry that the User has said is not one of their Accounts: a friend, a
company, a pocket they do not track. It is no longer offered as an Alias, in any
statement, until the User takes the word back or gives that very name to an Account. It
says nothing about the money: those transfers are external with or without it.
_Avoid_: ignored name, hidden name, blocked name

### Ingestion

**Upload Batch**:
One statement file's worth of Transactions, taken in as a single unit that is confirmed
or discarded whole. It remembers what became of every row of its file, the ones that
did not become Transactions included. An Account holds at most one unconfirmed Batch at a
time.

**Draft**:
A Batch that has not been confirmed yet. Its Transactions can be edited and count
towards the Balance shown for review, but not towards the Account's confirmed history.

**Reconciliation**:
The act, and the record, of confirming a Batch: the user compares the derived Balance
against both the Reported Balance and the figure in the banking app, and states that
this is what the Account was worth. The record keeps what each side said, including a
disagreement.
_Avoid_: check, verification, snapshot
