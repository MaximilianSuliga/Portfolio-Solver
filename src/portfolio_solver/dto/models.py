from __future__ import annotations

import math
import re
from datetime import date
from typing import Annotated, Self

from pydantic import BeforeValidator, Field, StrictBool, StrictStr, field_validator, model_validator

from .base import ConfigModel, Fraction, Name, NonNegative, Number
from .enums import (
    AggregationMethod,
    CorrelationInterpretation,
    Direction,
    Frequency,
    MetricId,
    RankingMethod,
    RateSource,
    SelectionMethod,
    SourceProvider,
)
from .filters import FilterConfig


def iso_day(value: object) -> date:
    if type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    raise ValueError("expected an ISO calendar date YYYY-MM-DD")


Day = Annotated[date, BeforeValidator(iso_day)]


class SourceConfig(ConfigModel):
    provider: SourceProvider
    start_date: Day
    end_date: Day
    frequency: Frequency = Frequency.MONTHLY

    @model_validator(mode="after")
    def dates(self) -> Self:
        if self.start_date >= self.end_date:
            raise ValueError("start_date must precede end_date")
        return self


class AssetConfig(ConfigModel):
    name: Name
    ticker: Name
    groups: dict[Name, Number] = Field(min_length=1)
    tags: dict[Name, StrictStr] = Field(min_length=1)
    currency: Name | None = None
    ter: NonNegative | None = None
    provider: Name | None = None


class AssetGroupConfig(ConfigModel):
    label: Name
    start: Day
    assets: tuple[AssetConfig, ...] = Field(min_length=1)

    @property
    def intended_month(self) -> date | None:
        match = re.fullmatch(r"(0[1-9]|1[0-2])_([0-9]{4})", self.label)
        if not match:
            return None
        return date(int(match[2]), int(match[1]), 1)


class PerformanceGuards(ConfigModel):
    minimum_annualized_volatility: NonNegative | None = None
    minimum_cagr: Number | None = None
    minimum_max_drawdown_magnitude: Fraction | None = None
    minimum_average_drawdown_episode_max_magnitude: Fraction | None = None


class MetricConfig(ConfigModel):
    enabled: StrictBool
    weight: NonNegative
    direction: Direction


class AggregationConfig(ConfigModel):
    method: AggregationMethod
    normalize_weights: StrictBool = True

    @field_validator("normalize_weights")
    @classmethod
    def normalization_required(cls, value: bool) -> bool:
        if not value:
            raise ValueError("the solver requires normalized metric weights")
        return value


class RankingConfig(ConfigModel):
    method: RankingMethod
    combination: AggregationConfig
    metrics: dict[MetricId, MetricConfig]

    @model_validator(mode="after")
    def check_weights(self) -> Self:
        total = sum(item.weight for item in self.metrics.values() if item.enabled)
        if total <= 0 or not math.isfinite(total):
            raise ValueError("enabled metrics require a finite, positive total weight")
        return self

    @property
    def normalized_weights(self) -> dict[MetricId, float]:
        active = {k: m.weight for k, m in self.metrics.items() if m.enabled and m.weight > 0}
        total = sum(active.values())
        return {key: value / total for key, value in active.items()}


class SelectionConfig(ConfigModel):
    enabled: StrictBool
    select_top: int = Field(strict=True, gt=0)
    method: SelectionMethod = SelectionMethod.GLOBAL_TOP_N
    correlation_interpretation: CorrelationInterpretation = CorrelationInterpretation.POSITIVE
    correlation_threshold: Fraction
    performance_guards: PerformanceGuards = Field(default_factory=PerformanceGuards)
    ranking: RankingConfig


class OvernightDepositConfig(ConfigModel):
    use_as_investable_asset: StrictBool
    use_as_sharpe_risk_free_rate: StrictBool
    rate_source: RateSource
    fixed_annual_rate: Number

    @property
    def fixed_annual_fraction(self) -> float:
        return self.fixed_annual_rate / 100.0


class DepositFile(ConfigModel):
    overnight_deposit: OvernightDepositConfig
    ecb_rates: dict[Day, Number] = Field(default_factory=dict)

    @model_validator(mode="after")
    def history_required(self) -> Self:
        if self.overnight_deposit.rate_source == RateSource.EFFECTIVE_DATED and not self.ecb_rates:
            raise ValueError("effective_dated requires ecb_rates")
        return self


class BenchmarkHolding(ConfigModel):
    weight: Fraction


class BenchmarkConfig(ConfigModel):
    name: Name
    holdings: dict[Name, BenchmarkHolding] = Field(min_length=1)

    @model_validator(mode="after")
    def full_investment(self) -> Self:
        total = math.fsum(h.weight for h in self.holdings.values())
        if not math.isclose(total, 1.0, abs_tol=1e-9, rel_tol=0):
            raise ValueError(f"benchmark weights sum to {total}, not 1")
        return self


class HierarchyConfig(ConfigModel):
    order: tuple[Name, ...] = Field(alias="Hierarchy", min_length=1)
    location: tuple[Name, ...]
    sector: tuple[Name, ...]
    management: tuple[Name, ...]
    factor: tuple[Name, ...]

    @model_validator(mode="after")
    def unique_values(self) -> Self:
        if set(self.order) - {"location", "sector", "management", "factor", "alphabet"}:
            raise ValueError("unknown display level")
        for sequence in (self.order, self.location, self.sector, self.management, self.factor):
            if len(set(sequence)) != len(sequence):
                raise ValueError("duplicate display preference")
        return self


class RunConfig(ConfigModel):
    source: SourceConfig
    asset_groups: tuple[AssetGroupConfig, ...]
    asset_filter: FilterConfig
    selection: SelectionConfig
    hierarchy: HierarchyConfig
    overnight_deposit: OvernightDepositConfig
    ecb_rates: dict[Day, Number]
    benchmarks: tuple[BenchmarkConfig, ...]
