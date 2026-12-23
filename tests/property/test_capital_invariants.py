from math import fsum, isclose

from hypothesis import given
from hypothesis import strategies as st

from portfolio_solver.capital.allocation import allocate_capital
from portfolio_solver.dto.capital import CurrentHoldingsConfig


@given(
    weights=st.lists(st.integers(min_value=1, max_value=10**8), min_size=1, max_size=100),
    scale=st.integers(min_value=1, max_value=10000),
    ratio=st.one_of(st.just(0.0), st.floats(min_value=1e-8, max_value=1000.0)),
)
def test_capital_invariants(weights: list[int], scale: int, ratio: float) -> None:
    def calculate(factor: int) -> dict[str, float]:
        allocation = allocate_capital(
            CurrentHoldingsConfig(
                current_holdings={f"A{i}": float(w * factor) for i, w in enumerate(weights)},
                new_cash_to_current_value_ratio=ratio,
            )
        )
        floors = allocation.protected_baselines
        assert isclose(fsum(allocation.normalized_holdings.values()), 1, abs_tol=1e-12)
        assert isclose(fsum(floors.values()) + allocation.new_cash_share, 1, abs_tol=1e-12)
        assert isclose(allocation.new_cash_share, ratio / (1 + ratio))
        assert all(0 < floor <= allocation.normalized_holdings[a] for a, floor in floors.items())
        return dict(floors)

    original, scaled = calculate(1), calculate(scale)
    for name in original:
        assert isclose(original[name], scaled[name], rel_tol=1e-12)
