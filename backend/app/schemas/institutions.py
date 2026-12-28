from pydantic import BaseModel, ConfigDict, Field

from app.core import Currency, Institution


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str = Field(description="What to send as an account's `product`.")


class InstitutionResponse(BaseModel):
    """One supported bank and what an account there can be."""

    model_config = ConfigDict(from_attributes=True)

    institution: Institution = Field(
        description="What to send as an account's `institution`."
    )
    name: str = Field(description="The bank's name, for display.")
    currencies: list[Currency]
    products: list[ProductResponse]
