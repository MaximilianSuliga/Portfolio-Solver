"""Bind the YAML files to typed inputs and resolve the configured asset universe."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .asset_eligibility_filter import AssetEligibilityFilter, EligibilityError, EligibilityResult
from .dto import AssetConfig, FilterConfig, RunConfig
from .dto.enums import Frequency, Severity
from .dto.models import (
    AssetGroupConfig,
    BenchmarkConfig,
    DepositFile,
    HierarchyConfig,
    SelectionConfig,
    SourceConfig,
)
from .yaml_reader import ConfigurationError, read_mapping

_Model = TypeVar("_Model", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class Diagnostic:
    severity: Severity
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class ResolvedGroup:
    label: str
    start: date
    intended_month: date | None
    introduced: tuple[AssetConfig, ...]
    cumulative: tuple[AssetConfig, ...]


@dataclass(frozen=True, slots=True)
class ConfigurationResult:
    config: RunConfig
    eligibility: EligibilityResult
    groups: tuple[ResolvedGroup, ...]
    diagnostics: tuple[Diagnostic, ...]

    @property
    def exit_code(self) -> int:
        return 2 if any(d.severity == Severity.ERROR for d in self.diagnostics) else 0


# Keep the helper importable on Python 3.11 as well as the project target (3.12).
def _parse(path: Path, model: type[_Model], wrapper: str | None = None) -> _Model:  # noqa: UP047
    data = read_mapping(path)
    if wrapper is not None and set(data) != {wrapper}:
        raise ConfigurationError(f"{path}: expected only the top-level key {wrapper!r}")
    try:
        return model.model_validate(data[wrapper] if wrapper is not None else data)
    except ValidationError as exc:
        raise ConfigurationError(f"{path}: {exc}") from exc


@dataclass(frozen=True, slots=True)
class AssetDefinitions:
    source: SourceConfig
    groups: tuple[AssetGroupConfig, ...]
    canonical: tuple[AssetConfig, ...]
    diagnostics: tuple[Diagnostic, ...]


def _assets(path: Path) -> AssetDefinitions:
    body = read_mapping(path)
    try:
        source = SourceConfig.model_validate(body.pop("pydata_source", None))
        groups: list[AssetGroupConfig] = []
        for label, raw in body.items():
            if not isinstance(raw, dict) or "label" in raw:
                raise ConfigurationError(f"invalid group entry {label!r}")
            group = AssetGroupConfig.model_validate({"label": label, **raw})
            if group.start > source.end_date:
                raise ConfigurationError(f"{label}: group starts after source end date")
            if source.frequency == Frequency.MONTHLY:
                month = group.intended_month
                if month is None or not group.start < month <= source.end_date:
                    raise ConfigurationError(
                        f"{label}: expected MM_YYYY after the price cutoff and within the run"
                    )
            groups.append(group)
        if not groups:
            raise ConfigurationError("at least one asset group is required")
        groups.sort(key=lambda g: (g.start, g.intended_month or g.start, g.label))
        tickers: dict[str, AssetConfig] = {}
        names: set[str] = set()
        exposures: set[str] = set()
        diagnostics: list[Diagnostic] = []
        for group in groups:
            for asset in group.assets:
                exposures.update(asset.groups)
                previous = tickers.get(asset.ticker)
                if previous is not None:
                    if previous != asset:
                        raise ConfigurationError(
                            f"conflicting definitions for ticker {asset.ticker}"
                        )
                    diagnostics.append(
                        Diagnostic(
                            Severity.WARNING,
                            "duplicate_ticker",
                            f"{group.label}: {asset.ticker} already introduced; counted once",
                        )
                    )
                    continue
                if asset.name in names:
                    raise ConfigurationError(f"conflicting tickers for asset name {asset.name}")
                names.add(asset.name)
                tickers[asset.ticker] = asset
        for asset in tickers.values():
            missing = exposures.difference(asset.groups)
            if missing:
                raise ConfigurationError(f"{asset.name}: missing exposures {sorted(missing)}")
        return AssetDefinitions(source, tuple(groups), tuple(tickers.values()), tuple(diagnostics))
    except ValueError as exc:
        raise ConfigurationError(f"{path}: {exc}") from exc


def _resolve(
    groups: tuple[AssetGroupConfig, ...], eligible: tuple[AssetConfig, ...]
) -> tuple[ResolvedGroup, ...]:
    remaining = {asset.ticker for asset in eligible}
    result: list[ResolvedGroup] = []
    cumulative: list[AssetConfig] = []
    for group in groups:
        introduced: list[AssetConfig] = []
        for asset in group.assets:
            if asset.ticker in remaining:
                introduced.append(asset)
                remaining.remove(asset.ticker)
        cumulative.extend(introduced)
        result.append(
            ResolvedGroup(
                group.label, group.start, group.intended_month, tuple(introduced), tuple(cumulative)
            )
        )
    return tuple(result)


@dataclass(frozen=True, slots=True)
class BenchmarkValidation:
    accepted: tuple[BenchmarkConfig, ...]
    rejected: tuple[Diagnostic, ...]


def _benchmarks(path: Path, eligible: tuple[AssetConfig, ...]) -> BenchmarkValidation:
    data = read_mapping(path)
    entries = data.get("benchmarks")
    if set(data) != {"benchmarks"} or not isinstance(entries, dict):
        raise ConfigurationError(f"{path}: expected benchmarks: followed by a mapping")
    available = {asset.name for asset in eligible}
    accepted: list[BenchmarkConfig] = []
    rejected: list[Diagnostic] = []
    for name, holdings in entries.items():
        try:
            benchmark = BenchmarkConfig.model_validate({"name": name, "holdings": holdings})
            missing = set(benchmark.holdings) - available
            if missing:
                raise ValueError(f"unknown or filtered constituents: {sorted(missing)}")
            accepted.append(benchmark)
        except ValueError as exc:
            rejected.append(Diagnostic(Severity.ERROR, "invalid_benchmark", f"{name}: {exc}"))
    return BenchmarkValidation(tuple(accepted), tuple(rejected))


class ConfigurationLoader:
    """Resolve a single input bundle; never downloads prices or writes YAML."""

    def load(
        self,
        directory: Path,
        *,
        filter_path: Path | None = None,
        protected_names: Iterable[str] = (),
    ) -> ConfigurationResult:
        assets = _assets(directory / "asset_groups.yaml")
        rules_path = filter_path if filter_path is not None else directory / "asset_filter.yaml"
        rules = _parse(rules_path, FilterConfig, "asset_filter")
        try:
            eligibility = AssetEligibilityFilter(rules).apply(
                assets.canonical, protected_names=protected_names
            )
        except EligibilityError as exc:
            raise ConfigurationError(f"{rules_path}: {exc}") from exc
        groups = _resolve(assets.groups, eligibility.eligible)
        benchmarks = _benchmarks(directory / "benchmarks.yaml", eligibility.eligible)
        deposit = _parse(directory / "overnight_deposit.yaml", DepositFile)
        config = RunConfig(
            source=assets.source,
            asset_groups=assets.groups,
            asset_filter=rules,
            selection=_parse(directory / "selection.yaml", SelectionConfig, "asset_selection"),
            hierarchy=_parse(directory / "hierarchy.yaml", HierarchyConfig),
            overnight_deposit=deposit.overnight_deposit,
            ecb_rates=dict(sorted(deposit.ecb_rates.items())),
            benchmarks=benchmarks.accepted,
        )
        diagnostics = list(assets.diagnostics)
        for group in groups:
            if not group.cumulative:
                diagnostics.append(
                    Diagnostic(
                        Severity.WARNING,
                        "empty_window",
                        f"{group.label}: no eligible configured assets",
                    )
                )
        diagnostics.extend(benchmarks.rejected)
        return ConfigurationResult(config, eligibility, groups, tuple(diagnostics))
