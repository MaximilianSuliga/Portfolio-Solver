"""Configuration DTOs only. Relative holdings and final weight limits use different units."""

from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictStr,
    model_validator,
)


def _identifier(value: str) -> str:
    if not value or value != value.strip():
        raise ValueError("expected a nonempty identifier without surrounding whitespace")
    return value


Name = Annotated[StrictStr, AfterValidator(_identifier)]
Fraction = Annotated[StrictFloat, Field(ge=0, le=1)]
PositiveAmount = Annotated[StrictFloat, Field(gt=0)]
CashRatio = Annotated[StrictFloat, Field(ge=0)]


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class CurrentHoldingsConfig(_Config):
    # Relative weights (70:30 and 0.7:0.3 mean the same thing).
    current_holdings: dict[Name, PositiveAmount] = Field(min_length=1)
    new_cash_to_current_value_ratio: CashRatio


class CategoryBounds(_Config):
    minimum: Fraction | None = None
    maximum: Fraction | None = None

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if self.minimum is None and self.maximum is None:
            raise ValueError("configure at least one category bound")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("category minimum cannot exceed maximum")
        return self


class CascadeRelaxationPermissions(_Config):
    allow_asset_maximums: StrictBool = False
    allow_category_maximums: StrictBool = False


class ConstraintConfig(_Config):
    default_asset_maximum: Fraction = 1.0
    asset_maximums: dict[Name, Fraction] = Field(default_factory=dict)
    category_bounds: dict[Name, CategoryBounds] = Field(default_factory=dict)
    cascade_relaxation: CascadeRelaxationPermissions = Field(
        default_factory=CascadeRelaxationPermissions
    )

    def maximum_for(self, name: str) -> float:
        return self.asset_maximums.get(name, self.default_asset_maximum)


class CapitalConfig(_Config):
    """The two additional sections of a run, not a replacement for RunConfig."""

    portfolio: CurrentHoldingsConfig
    constraints: ConstraintConfig
