"""Validate one configuration and preview the configured universe."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from ..configuration_loader import ConfigurationLoader
from ..yaml_reader import ConfigurationError


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path("config"))
    parser.add_argument(
        "--filter", dest="filter_path", type=Path, help="replace the default filter for this run"
    )
    parser.add_argument(
        "--protected",
        action="append",
        default=[],
        metavar="ASSET_NAME",
        help="current configured holding; repeat for multiple holdings",
    )
    args = parser.parse_args(argv)
    try:
        loaded = ConfigurationLoader().load(
            args.directory, filter_path=args.filter_path, protected_names=args.protected
        )
    except ConfigurationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    config = loaded.config
    eligible = loaded.eligibility
    active = "enabled" if config.asset_filter.enabled else "disabled"
    print(f"Filter: {args.filter_path or args.directory / 'asset_filter.yaml'} ({active})")
    print(f"Eligible: {len(eligible.eligible)} | excluded: {len(eligible.excluded_names)}")
    print("Eligible names:", ", ".join(a.name for a in eligible.eligible) or "(none)")
    for group in loaded.groups:
        month = group.intended_month.strftime("%Y-%m") if group.intended_month else "-"
        print(
            f"{group.label}: cutoff={group.start}, intended month={month}, "
            f"new={len(group.introduced)}, cumulative={len(group.cumulative)}"
        )
    selection = config.selection
    print(
        f"{selection.method}: top {selection.select_top}, "
        f"{selection.correlation_interpretation} correlation > {selection.correlation_threshold:g}"
    )
    deposit = config.overnight_deposit
    print(
        f"Deposit source={deposit.rate_source}, fixed setting={deposit.fixed_annual_rate:g}% per year"
    )
    print(f"Accepted benchmark definitions: {len(config.benchmarks)}")
    for diagnostic in loaded.diagnostics:
        print(
            f"{diagnostic.severity.upper()} [{diagnostic.code}] {diagnostic.message}",
            file=sys.stderr,
        )
    return loaded.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
