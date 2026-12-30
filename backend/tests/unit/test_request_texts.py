"""What every free text a request writes has in common, whichever field it is.

A table over the request schemas rather than a call per endpoint: the rule is
one type, and what can go wrong is a field that was not given it.
"""

import pytest
from pydantic import BaseModel, ValidationError

from app.schemas import (
    AccountUpdate,
    CategoryGroupUpdate,
    CategoryUpdate,
    OutsideNameUpdate,
    PurchaseUpdate,
    ReimbursementCreate,
    TransactionUpdate,
)

WITH_NUL = "auto_test\x00text"


@pytest.mark.parametrize(
    ("schema", "field"),
    [
        (AccountUpdate, "name"),
        (AccountUpdate, "aliases"),
        (OutsideNameUpdate, "name"),
        (CategoryUpdate, "name"),
        (CategoryUpdate, "description"),
        (CategoryGroupUpdate, "name"),
        (TransactionUpdate, "note"),
        (TransactionUpdate, "merchant"),
        (ReimbursementCreate, "note"),
        (PurchaseUpdate, "merchant"),
        (PurchaseUpdate, "description"),
    ],
    ids=lambda part: getattr(part, "__name__", part),
)
def test_a_text_postgres_cannot_store_is_refused_at_its_field(
    schema: type[BaseModel], field: str
):
    # PostgreSQL text holds any character but NUL: let through, it would come
    # back as a 500 from the driver instead of a 422 beside the field.
    value = [WITH_NUL] if field == "aliases" else WITH_NUL
    with pytest.raises(ValidationError) as refused:
        schema.model_validate({field: value})

    found = {(e["loc"][0], e["type"]) for e in refused.value.errors()}
    assert (field, "text_not_storable") in found
