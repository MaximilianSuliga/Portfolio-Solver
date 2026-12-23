"""Normalize current holdings exactly once and calculate valuation-date floors."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from math import fsum, isclose
from types import MappingProxyType

from portfolio_solver.dto.capital import CapitalConfig, CurrentHoldingsConfig


@dataclass(frozen=True, slots=True)
class CapitalAllocation:
    new_cash_to_current_value_ratio: float
    new_cash_share: float
    normalized_holdings: Mapping[str, float]
    protected_baselines: Mapping[str, float]

    def floor_for(self, name: str) -> float:
        return self.protected_baselines.get(name, 0.0)


def allocate_capital(portfolio: CurrentHoldingsConfig) -> CapitalAllocation:
    holdings = portfolio.current_holdings
    ratio = portfolio.new_cash_to_current_value_ratio
    # Scaling first avoids overflow when adding large, but finite, relative weights.
    largest = max(holdings.values())
    scaled = {key: amount / largest for key, amount in holdings.items()}
    total = fsum(scaled.values())
    normalized = {key: amount / total for key, amount in scaled.items()}
    denominator = 1.0 + ratio
    share = ratio / denominator
    floors = {key: weight / denominator for key, weight in normalized.items()}
    if any(value <= 0 for value in floors.values()):
        raise ValueError("a protected floor underflowed; check the relative weight scales")
    if ratio > 0 and (share >= 1.0 or denominator == 1.0):
        raise ValueError("cash ratio cannot be represented reliably with float precision")
    if not isclose(fsum(floors.values()) + share, 1.0, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError("protected floors plus new capital do not sum to 1")
    return CapitalAllocation(
        new_cash_to_current_value_ratio=ratio,
        new_cash_share=share,
        normalized_holdings=MappingProxyType(normalized),
        protected_baselines=MappingProxyType(floors),
    )


@dataclass(frozen=True, slots=True)
class FloorConflict:
    asset: str
    baseline: float
    original_maximum: float


@dataclass(frozen=True, slots=True)
class CapitalPreview:
    allocation: CapitalAllocation
    conflicts: tuple[FloorConflict, ...]
    inactive_maximums: tuple[str, ...]


def preview_capital(
    config: CapitalConfig,
    *,
    configured_names: Collection[str],
    eligible_names: Collection[str],
    categories: Collection[str],
) -> CapitalPreview:
    """Receive the full filtered registry, not a top-N selection or a single window."""
    known = set(configured_names)
    eligible = set(eligible_names)
    held = set(config.portfolio.current_holdings)
    limits = config.constraints
    capped = set(limits.asset_maximums)
    problems = []
    for label, missing in (
        ("eligible but not configured", eligible - known),
        ("unknown holding", held - known),
        ("filtered protected holding", (held & known) - eligible),
        ("unknown asset maximum", capped - known),
        ("unknown category", set(limits.category_bounds) - set(categories)),
    ):
        if missing:
            problems.append(f"{label}: {', '.join(sorted(missing))}")
    if problems:
        raise ValueError("; ".join(problems))

    allocation = allocate_capital(config.portfolio)
    conflicts = tuple(
        FloorConflict(name, floor, limits.maximum_for(name))
        for name, floor in sorted(allocation.protected_baselines.items())
        if floor > limits.maximum_for(name) + 1e-12
    )
    return CapitalPreview(allocation, conflicts, tuple(sorted(capped - eligible)))
