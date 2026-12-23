from math import fsum

import pytest
from pydantic import ValidationError

from portfolio_solver.capital.allocation import allocate_capital, preview_capital
from portfolio_solver.dto.capital import CapitalConfig, ConstraintConfig, CurrentHoldingsConfig


def holdings(a: float, b: float, ratio: float) -> CurrentHoldingsConfig:
    return CurrentHoldingsConfig(
        current_holdings={"A": a, "B": b}, new_cash_to_current_value_ratio=ratio
    )


@pytest.mark.parametrize(
    ("a", "b", "ratio", "floor_a", "floor_b", "new"),
    [
        (70, 30, 0.30, 70 / 130, 30 / 130, 30 / 130),
        (0.7, 0.3, 0.30, 70 / 130, 30 / 130, 30 / 130),
        (20, 80, 1, 0.1, 0.4, 0.5),
        (20, 80, 0, 0.2, 0.8, 0.0),
        (1, 1, 3, 0.125, 0.125, 0.75),
        (1e308, 1e308, 1, 0.25, 0.25, 0.5),
    ],
)
def test_examples(
    a: float, b: float, ratio: float, floor_a: float, floor_b: float, new: float
) -> None:
    result = allocate_capital(holdings(a, b, ratio))
    assert result.new_cash_share == pytest.approx(new)
    assert result.floor_for("A") == pytest.approx(floor_a)
    assert result.floor_for("B") == pytest.approx(floor_b)
    assert result.floor_for("unheld") == 0
    assert fsum(result.normalized_holdings.values()) == pytest.approx(1)
    assert fsum(result.protected_baselines.values()) + new == pytest.approx(1)


@pytest.mark.parametrize("bad", [False, -1, "0.50", float("inf"), float("nan"), None])
def test_invalid_ratio(bad: object) -> None:
    with pytest.raises(ValidationError):
        CurrentHoldingsConfig.model_validate(
            {"current_holdings": {"A": 1}, "new_cash_to_current_value_ratio": bad}
        )


@pytest.mark.parametrize(
    "bad",
    [{}, {"A": 0}, {"A": -2}, {" A": 1}, {"": 1}, {"A": True}, {"A": float("inf")}],
)
def test_invalid_holdings(bad: object) -> None:
    with pytest.raises(ValidationError):
        CurrentHoldingsConfig.model_validate(
            {"current_holdings": bad, "new_cash_to_current_value_ratio": 0}
        )


@pytest.mark.parametrize(
    "bad",
    [
        {"asset_minimums": {"A": 0.2}},
        {"default_asset_maximum": 1.01},
        {"asset_maximums": {"A": -0.2}},
        {"category_bounds": {"USA": {"minimum": 0.5, "maximum": 0.2}}},
        {"category_bounds": {"USA": {}}},
        {"category_bounds": {"USA": {"maximum": True}}},
        {"category_bounds": {"USA": {"minimum": float("nan")}}},
        {"cascade_relaxation": {"allow_category_minimums": True}},
        {"cascade_relaxation": {"allow_asset_maximums": "yes"}},
    ],
)
def test_unsupported_limits(bad: object) -> None:
    with pytest.raises(ValidationError):
        ConstraintConfig.model_validate(bad)


def test_override_and_defaults() -> None:
    limits = ConstraintConfig(default_asset_maximum=0.3, asset_maximums={"B": 0.8})
    assert limits.maximum_for("A") == 0.3
    assert limits.maximum_for("B") == 0.8
    assert not limits.cascade_relaxation.allow_asset_maximums
    assert not limits.cascade_relaxation.allow_category_maximums


@pytest.mark.parametrize(
    ("known", "eligible", "message"),
    [
        ("A", "A", "unknown holding"),
        ("AB", "B", "filtered protected holding"),
        ("AB", "ABC", "eligible but not configured"),
    ],
)
def test_universe_errors(known: str, eligible: str, message: str) -> None:
    config = CapitalConfig(portfolio=holdings(70, 30, 0.3), constraints=ConstraintConfig())
    with pytest.raises(ValueError, match=message):
        preview_capital(
            config, configured_names=set(known), eligible_names=set(eligible), categories=[]
        )


def test_inactive_limit_does_not_reintroduce_an_asset() -> None:
    config = CapitalConfig(
        portfolio=holdings(70, 30, 0.3),
        constraints=ConstraintConfig(asset_maximums={"C": 0.4}),
    )
    output = preview_capital(
        config, configured_names=["A", "B", "C"], eligible_names=["A", "B"], categories=[]
    )
    assert output.inactive_maximums == ("C",)
    assert "C" not in output.allocation.protected_baselines


def test_unrepresentable_cash_ratio_fails_loudly() -> None:
    with pytest.raises(ValueError, match="float precision"):
        allocate_capital(holdings(1, 1, 1e250))
