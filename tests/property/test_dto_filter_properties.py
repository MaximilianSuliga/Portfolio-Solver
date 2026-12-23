from hypothesis import given
from hypothesis import strategies as st

from portfolio_solver.asset_eligibility_filter import AssetEligibilityFilter
from portfolio_solver.dto import AssetConfig, FilterConfig


@given(
    exposures=st.lists(st.floats(min_value=0, max_value=1), max_size=30),
    threshold=st.floats(min_value=0, max_value=1),
)
def test_partition_and_idempotence(exposures: list[float], threshold: float) -> None:
    assets = tuple(
        AssetConfig(
            name=f"Asset_{index}",
            ticker=f"T{index}",
            groups={"Low_Vola": value},
            tags={"Asset_type": "Equity"},
        )
        for index, value in enumerate(exposures)
    )
    config = FilterConfig.model_validate(
        {
            "enabled": True,
            "expression": {"field": "groups.Low_Vola", "op": ">=", "value": threshold},
        }
    )
    gate = AssetEligibilityFilter(config)
    result = gate.apply(assets)
    expected = tuple(a for a in assets if a.groups["Low_Vola"] >= threshold)
    assert result.eligible == expected
    assert len(result.eligible) + len(result.excluded_names) == len(assets)
    assert gate.apply(result.eligible).eligible == result.eligible
    assert gate.apply(result.eligible).excluded_names == ()
