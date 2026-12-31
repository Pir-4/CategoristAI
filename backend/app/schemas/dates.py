"""The days a request may name."""

from datetime import date
from typing import Annotated

from pydantic import Field

SensibleDate = Annotated[date, Field(ge=date(2000, 1, 1), lt=date(2100, 1, 1))]
"""In a year that can be meant: a slip in it would lead where nobody looks, or
past the first or the last date there is."""
