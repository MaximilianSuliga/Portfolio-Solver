from collections.abc import Mapping
from itertools import product

import pytest
from pydantic import ValidationError

from portfolio_solver.asset_eligibility_filter import AssetEligibilityFilter, EligibilityError
from portfolio_solver.dto import AssetConfig, FilterConfig, FilterOp
from portfolio_solver.dto.enums import Direction, MetricId
from portfolio_solver.dto.filters import Comparison
from portfolio_solver.dto.models import RankingConfig


def asset(exposure: float = 0.75, kind: str = "Equity") -> AssetConfig:
    return AssetConfig(
        name="A",
        ticker="A.DE",
        groups={"Low_Vola": exposure},
        tags={"Asset_type": kind, "management": "passive"},
    )


def gate(rule: Mapping[str, object]) -> AssetEligibilityFilter:
    return AssetEligibilityFilter(
        FilterConfig.model_validate({"enabled": True, "expression": rule})
    )


def low() -> dict[str, object]:
    return {"op": ">=", "field": "groups.Low_Vola", "value": 0.75}


def not_swap() -> dict[str, object]:
    return {"op": "!=", "field": "tags.Asset_type", "value": "Swaps"}


@pytest.mark.parametrize(
    ("op", "expected"),
    [
        (">=", True),
        (">", False),
        ("==", True),
        ("!=", False),
        ("<", False),
        ("<=", True),
    ],
)
def test_numeric_boundary(op: str, expected: bool) -> None:
    assert gate({**low(), "op": op}).matches(asset()) is expected


def test_actual_enum() -> None:
    assert Comparison.model_validate(low()).op is FilterOp.GE


def test_boolean_truth_table() -> None:
    for x, kind in product([0.0, 0.7499, 0.75, 1.0], ["Equity", "Swaps"]):
        item = asset(x, kind)
        rules = [low(), not_swap()]
        assert gate({"op": "or", "rules": rules}).matches(item) == (x >= 0.75 or kind != "Swaps")
        assert gate({"op": "and", "rules": rules}).matches(item) == (x >= 0.75 and kind != "Swaps")


def test_nested_membership() -> None:
    rule = {
        "op": "not",
        "rule": {"op": "in", "field": "tags.Asset_type", "values": ["Swaps", "Bonds"]},
    }
    assert gate(rule).matches(asset())
    assert not gate(rule).matches(asset(kind="Bonds"))


@pytest.mark.parametrize(
    "field,value", [("tags.management", "passive"), ("name", "A"), ("ticker", "A.DE")]
)
def test_text(field: str, value: str) -> None:
    assert gate({"field": field, "op": "==", "value": value}).matches(asset())


@pytest.mark.parametrize(
    "rule",
    [
        {**low(), "op": "eval"},
        {**low(), "op": "=>"},
        {**low(), "field": "__class__"},
        {**low(), "value": "0.75"},
        {**low(), "value": True},
        {**low(), "value": float("nan")},
        {**low(), "value": float("inf")},
        {**low(), "extra": False},
        {**not_swap(), "op": ">"},
        {**not_swap(), "value": 1},
        {"op": "and", "rules": []},
        {"op": "not", "rules": [low()]},
        {"op": "in", "field": "groups.Low_Vola", "values": ["1"]},
        {"op": "in", "field": "tags.Asset_type", "values": []},
        {"op": "or", "rules": [{"op": "eval"}]},
    ],
)
def test_invalid_rule(rule: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        gate(rule)


def test_disabled() -> None:
    assert AssetEligibilityFilter(FilterConfig(enabled=False)).matches(asset())


def test_missing_expression() -> None:
    with pytest.raises(ValidationError):
        FilterConfig(enabled=True)


@pytest.mark.parametrize("op", ["and", "or"])
def test_no_hidden_missing_field(op: str) -> None:
    rule = {"op": op, "rules": [low(), {**not_swap(), "field": "tags.asset_type"}]}
    with pytest.raises(EligibilityError, match=r"tags\.asset_type"):
        gate(rule).matches(asset(0.0 if op == "and" else 1.0))


def test_missing_exposure_not_zero() -> None:
    with pytest.raises(EligibilityError, match="low_vola"):
        gate({**low(), "field": "groups.low_vola"}).matches(asset())


def test_protected_holding_conflict() -> None:
    with pytest.raises(EligibilityError, match="excludes protected"):
        gate(low()).apply([asset(0.1)], protected_names=("A",))


def test_eligible_protected_holding() -> None:
    assert gate(low()).apply([asset()], protected_names=("A",)).eligible == (asset(),)


def test_unknown_holding() -> None:
    with pytest.raises(EligibilityError, match="unknown protected"):
        gate(low()).apply([asset()], protected_names=("B",))


def rank(weight: float) -> RankingConfig:
    return RankingConfig.model_validate(
        {
            "method": "percentile_composite",
            "combination": {"method": "weighted_geometric_mean", "normalize_weights": True},
            "metrics": {
                "sharpe_ratio": {
                    "enabled": True,
                    "weight": weight,
                    "direction": "higher_is_better",
                },
                "calmar_ratio": {"enabled": False, "weight": 1.0, "direction": "lower_is_better"},
            },
        }
    )


def test_normalization_and_direction() -> None:
    assert rank(2.0).normalized_weights == {MetricId.SHARPE: 1.0}
    assert rank(2.0).metrics[MetricId.CALMAR].direction is Direction.LOWER


@pytest.mark.parametrize("weight", [-1.0, 0.0, float("inf")])
def test_invalid_weights(weight: float) -> None:
    with pytest.raises(ValidationError):
        rank(weight)
