"""A closed, recursive expression language. No Python expressions are accepted."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StrictStr, model_validator

from .base import ConfigModel, Name, Number
from .enums import FilterOp


class Comparison(ConfigModel):
    op: Literal[FilterOp.EQ, FilterOp.NE, FilterOp.GT, FilterOp.GE, FilterOp.LT, FilterOp.LE]
    field: Name
    value: Number | StrictStr

    @model_validator(mode="after")
    def check_types(self) -> Self:
        if self.field.startswith("groups.") and self.field[7:].strip():
            if isinstance(self.value, str):
                raise ValueError("groups.<key> requires a numeric value, not quoted text")
        elif self.field in {"name", "ticker"} or (
            self.field.startswith("tags.") and self.field[5:].strip()
        ):
            if self.op not in (FilterOp.EQ, FilterOp.NE) or not isinstance(self.value, str):
                raise ValueError("text comparisons require == or != and a string value")
        else:
            raise ValueError("expected groups.<key>, tags.<key>, name or ticker")
        return self


class TagMembership(ConfigModel):
    op: Literal[FilterOp.IN]
    field: Annotated[Name, Field(pattern=r"^tags\..+$")]
    values: tuple[StrictStr, ...] = Field(min_length=1)


class Junction(ConfigModel):
    op: Literal[FilterOp.AND, FilterOp.OR]
    rules: tuple[Expression, ...] = Field(min_length=1)


class Negation(ConfigModel):
    op: Literal[FilterOp.NOT]
    rule: Expression


Expression = Annotated[
    Comparison | TagMembership | Junction | Negation,
    Field(discriminator="op"),
]
Junction.model_rebuild()
Negation.model_rebuild()


class FilterConfig(ConfigModel):
    enabled: StrictBool
    expression: Expression | None = None

    @model_validator(mode="after")
    def require_expression(self) -> Self:
        if self.enabled and self.expression is None:
            raise ValueError("an enabled asset filter requires an expression")
        return self
