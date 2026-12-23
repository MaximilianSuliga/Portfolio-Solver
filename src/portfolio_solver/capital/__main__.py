"""Read-only capital preview. Exit 0: screens passed; 1: input error; 2: cap conflict."""

import argparse
import sys
from collections.abc import Sequence
from math import fsum
from pathlib import Path

from .allocation import preview_capital
from .loader import load_capital_config
from .preview_adapter import read_preview_registry


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--portfolio", type=Path)
    parser.add_argument("--constraints", type=Path)
    parser.add_argument("--filter", type=Path)
    args = parser.parse_args(argv)
    try:
        config = load_capital_config(
            args.directory, portfolio=args.portfolio, constraints=args.constraints
        )
        registry = read_preview_registry(args.directory, filter_path=args.filter)
        result = preview_capital(
            config,
            configured_names=registry.configured,
            eligible_names=registry.eligible,
            categories=registry.categories,
        )
    except (ValueError, RecursionError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 1

    for notice in registry.notices:
        print(f"NOTE: {notice}")
    for name in result.inactive_maximums:
        print(f"NOTE: inactive asset cap on filtered asset: {name}")

    capital = result.allocation
    print(f"New cash / current value: {capital.new_cash_to_current_value_ratio:.6%}")
    print(f"New cash / final value:   {capital.new_cash_share:.6%}")
    if capital.new_cash_share == 0:
        print("No new investment available.")
    print(f"{'Holding':25} {'Current':>13} {'Floor':>13} {'Original cap':>13}")
    for name, weight in sorted(capital.normalized_holdings.items()):
        limit = config.constraints.maximum_for(name)
        print(f"{name:25} {weight:13.6%} {capital.floor_for(name):13.6%} {limit:13.6%}")
    print(f"Protected total: {fsum(capital.protected_baselines.values()):.6%}")
    for category, bounds in sorted(config.constraints.category_bounds.items()):
        print(f"{category}: minimum={bounds.minimum}, maximum={bounds.maximum}")
    permissions = config.constraints.cascade_relaxation
    print(
        "Cascade permissions only: "
        f"asset caps={permissions.allow_asset_maximums}, "
        f"category caps={permissions.allow_category_maximums}"
    )
    for conflict in result.conflicts:
        print(
            f"CONFLICT: {conflict.asset} floor {conflict.baseline:.6%} "
            f"exceeds original cap {conflict.original_maximum:.6%}"
        )
    print("Preliminary checks only. No maximum relaxed; joint feasibility not tested.")
    return 2 if result.conflicts else 0


if __name__ == "__main__":
    raise SystemExit(main())
