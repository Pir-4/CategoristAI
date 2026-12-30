from pydantic import AfterValidator
from pydantic_core import PydanticCustomError


def _refuse_nul(text: str) -> str:
    if "\x00" in text:
        raise PydanticCustomError(
            "text_not_storable",
            "The text holds an invisible character that cannot be saved. "
            "Type it again.",
        )
    return text


# For every free text a request writes. PostgreSQL text holds any character
# but NUL, and JSON can carry one: unchecked, it is the driver that refuses it,
# as a 500 that names no field.
Storable = AfterValidator(_refuse_nul)
