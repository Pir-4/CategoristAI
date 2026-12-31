"""Pending payments that a later statement should have and does not.

A payment is recognised by its second and its amount (`transaction_identity`).
The bank may book it at another amount, or drop it: then the statement adds a
Transaction beside the pending one, or says nothing, and the Available Balance
stays short for good. Which of these happened no rule can tell, so the Draft
asks the owner.

Nothing changes until the owner confirms (ADR-0002). A Draft keeps the
questions as `MissingPayment` rows and is counted with the answers applied
(`with_answers`); confirming carries them out (`apply_answers`).
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import CATEGORISABLE_TYPES, BankState, MissingPaymentAnswer
from app.core.exceptions import (
    MissingPaymentNotFoundError,
    SamePaymentNotFoundError,
)
from app.models import MissingPayment, Transaction, UploadBatch, User
from app.services.bank_updates import detached_copy, with_updates
from app.services.ownership import owned_transactions
from app.services.settlement import status_of

logger = structlog.get_logger(__name__)

_BEFORE = timedelta(days=1)
_AFTER = timedelta(days=14)
"""How far from the pending payment the same one may be dated: a shop that
charges on dispatch does it days later, and hardly ever earlier."""

_MOST_OFFERED = 10


@dataclass(frozen=True, slots=True)
class MissingPaymentView:
    """One question, the answer it has, and what the payment could be."""

    transaction: Transaction
    answer: MissingPaymentAnswer
    same_as_id: UUID | None
    candidates: list[Transaction]
    """The Transactions it may be, the likeliest first."""


async def ask_about_missing(
    session: AsyncSession,
    batch: UploadBatch,
    reported: list[Transaction],
    found: Collection[UUID],
) -> int:
    """Keep a question for each pending payment this Batch's file covers and
    does not have, and say how many there are. `reported` are the rows of the
    file, `found` the stored Transactions they are about.

    An export is cut by the day a payment was made or by the day it was
    booked, and does not say which. So it surely covers a payment made from
    the first booking in it to the last purchase in it, and no other.
    """
    if not reported:
        return 0
    result = await session.execute(
        select(Transaction.id).where(
            Transaction.account_id == batch.account_id,
            Transaction.bank_state == BankState.PENDING,
            Transaction.batch_id != batch.id,
            Transaction.id.not_in(found),
            Transaction.start_date.between(
                min(each.completed_date for each in reported),
                max(each.start_date for each in reported),
            ),
        )
    )
    questions = [
        MissingPayment(batch_id=batch.id, transaction_id=transaction_id)
        for transaction_id in result.scalars()
    ]
    session.add_all(questions)
    return len(questions)


async def _questions(
    session: AsyncSession, batch_id: UUID
) -> dict[UUID, MissingPayment]:
    """By the id of the payment. Only ever called with a Batch resolved
    through `ownership`, or one being created."""
    result = await session.execute(
        select(MissingPayment).where(MissingPayment.batch_id == batch_id)
    )
    return {each.transaction_id: each for each in result.scalars()}


async def with_answers(
    session: AsyncSession,
    batch_id: UUID,
    transactions: Iterable[Transaction],
) -> list[Transaction]:
    """The Transactions as the answers leave them: a cancelled payment is a
    reverted copy, one that is another Transaction is left out. For a
    confirmed Batch nothing differs."""
    questions = await _questions(session, batch_id)
    seen = []
    for transaction in transactions:
        question = questions.get(transaction.id)
        if question is not None:
            if question.answer is MissingPaymentAnswer.SAME_PAYMENT:
                continue
            if question.answer is MissingPaymentAnswer.CANCELLED:
                transaction = detached_copy(transaction)
                transaction.bank_state = BankState.REVERTED
        seen.append(transaction)
    return seen


def _could_be(payment: Transaction, other: Transaction) -> bool:
    """Whether the bank may have made `other` of a pending payment: money the
    same way, at about the same time, that did move or is about to."""
    return (
        other.bank_state is not BankState.REVERTED
        and other.batch_id is not None
        and (other.amount < 0) == (payment.amount < 0)
        and -_BEFORE <= other.start_date - payment.start_date <= _AFTER
    )


def _candidates(
    payment: Transaction, transactions: list[Transaction]
) -> list[Transaction]:
    """The Transactions a payment may be: the same amount first, then the
    same name, then the closest amount and moment."""

    def unlikeness(other: Transaction):
        amount = abs(
            (other.amount - other.fee) - (payment.amount - payment.fee)
        )
        return (
            amount != 0,
            other.merchant != payment.merchant,
            amount,
            abs(other.start_date - payment.start_date),
        )

    likely = [each for each in transactions if _could_be(payment, each)]
    return sorted(likely, key=unlikeness)[:_MOST_OFFERED]


async def missing_payments(
    session: AsyncSession, user: User, batch: UploadBatch
) -> list[MissingPaymentView]:
    """What this Draft asks about, the newest payment first. Nothing once the
    Batch is confirmed."""
    questions = await _questions(session, batch.id)
    if not questions:
        return []
    result = await session.execute(
        owned_transactions(user).where(
            Transaction.account_id == batch.account_id
        )
    )
    # Named and dated as the Draft would leave them.
    transactions = await with_updates(session, batch.id, result.scalars())
    payments = [each for each in transactions if each.id in questions]
    others = [each for each in transactions if each.id not in questions]
    chosen = {each.same_as_id: each for each in questions.values()}
    return [
        MissingPaymentView(
            transaction=payment,
            answer=questions[payment.id].answer,
            same_as_id=questions[payment.id].same_as_id,
            # One Transaction is one payment, so not the choice of another.
            candidates=_candidates(
                payment,
                [
                    each
                    for each in others
                    if chosen.get(each.id, questions[payment.id])
                    is questions[payment.id]
                ],
            ),
        )
        for payment in sorted(
            payments, key=lambda each: (each.start_date, each.id), reverse=True
        )
    ]


async def answer_missing(
    session: AsyncSession,
    user: User,
    batch: UploadBatch,
    transaction_id: UUID,
    answer: MissingPaymentAnswer,
    same_as_id: UUID | None,
) -> None:
    """Keep the owner's answer beside the Draft. Not committed.

    `batch` is a Draft locked by the caller. `same_as_id` has to be one of
    the Transactions offered, which also makes it the user's own.
    """
    views = await missing_payments(session, user, batch)
    view = next((v for v in views if v.transaction.id == transaction_id), None)
    if view is None:
        raise MissingPaymentNotFoundError(transaction_id=str(transaction_id))
    if same_as_id is not None and same_as_id not in {
        each.id for each in view.candidates
    }:
        raise SamePaymentNotFoundError(
            transaction_id=str(transaction_id), same_as_id=str(same_as_id)
        )
    question = (await _questions(session, batch.id))[transaction_id]
    question.answer = answer
    question.same_as_id = same_as_id


def _hand_over(payment: Transaction, same: Transaction) -> None:
    """Give the owner's work on a pending payment to the Transaction it turned
    out to be. What that one already has stays. Never a Reimbursement: only a
    card payment can be pending, and only a transfer is in one."""
    if (
        same.category_id is None
        and same.reimbursement_id is None
        and same.transaction_type in CATEGORISABLE_TYPES
    ):
        same.category_id = payment.category_id
        same.status = status_of(
            has_category=same.category_id is not None, settled=False
        )
    if same.category_id is not None and same.spread is None:
        same.spread = payment.spread
    if same.note is None:
        same.note = payment.note


async def apply_answers(session: AsyncSession, batch: UploadBatch) -> int:
    """Carry out what the owner said of the missing payments, and say how
    many changed. The questions go with it. Not committed: that is the
    confirmation's to do.

    A payment that is another Transaction is deleted in favour of that one,
    whose figures are the bank's last word.
    """
    questions = await _questions(session, batch.id)
    ids = {*questions, *(each.same_as_id for each in questions.values())}
    # Locked: the owner may be filing one of them in another tab.
    result = await session.execute(
        select(Transaction).where(Transaction.id.in_(ids)).with_for_update()
    )
    rows = {each.id: each for each in result.scalars()}
    await session.execute(
        delete(MissingPayment).where(MissingPayment.batch_id == batch.id)
    )
    changed = 0
    for transaction_id, question in questions.items():
        payment = rows[transaction_id]
        if question.answer is MissingPaymentAnswer.STILL_PENDING:
            continue
        if question.same_as_id is None:
            payment.bank_state = BankState.REVERTED
        else:
            _hand_over(payment, rows[question.same_as_id])
            await session.delete(payment)
        changed += 1
        logger.info(
            "missing_payment.resolved",
            batch_id=str(batch.id),
            transaction_id=str(transaction_id),
            answer=str(question.answer),
            same_as_id=(
                str(question.same_as_id) if question.same_as_id else None
            ),
        )
    return changed


async def drop_questions(session: AsyncSession, batch: UploadBatch) -> None:
    """Forget what a discarded Draft asked. Not committed."""
    await session.execute(
        delete(MissingPayment).where(MissingPayment.batch_id == batch.id)
    )
