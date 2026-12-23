"""The early eligibility gate for configured (not generated) assets."""

from collections.abc import Iterable
from dataclasses import dataclass

from .dto import AssetConfig, FilterConfig, FilterOp
from .dto.filters import Comparison, Expression, Junction, Negation, TagMembership


class EligibilityError(ValueError):
    """Invalid asset metadata or an ineligible current holding."""


@dataclass(frozen=True, slots=True)
class EligibilityResult:
    eligible: tuple[AssetConfig, ...]
    excluded_names: tuple[str, ...]


class AssetEligibilityFilter:
    """Evaluate a single run-wide rule on the canonical configured universe."""

    def __init__(self, config: FilterConfig) -> None:
        self._config = config

    def apply(
        self, assets: Iterable[AssetConfig], *, protected_names: Iterable[str] = ()
    ) -> EligibilityResult:
        eligible: list[AssetConfig] = []
        excluded: list[str] = []
        protected = set(protected_names)
        for asset in assets:
            if self.matches(asset):
                eligible.append(asset)
            else:
                excluded.append(asset.name)
        unknown = protected - {a.name for a in eligible} - set(excluded)
        if unknown:
            raise EligibilityError(f"unknown protected configured holdings: {sorted(unknown)}")
        conflict = protected.intersection(excluded)
        if conflict:
            raise EligibilityError(
                f"metadata filter excludes protected holdings: {sorted(conflict)}"
            )
        return EligibilityResult(tuple(eligible), tuple(excluded))

    def matches(self, asset: AssetConfig) -> bool:
        rule = self._config.expression
        if not self._config.enabled:
            return True
        if rule is None:
            raise EligibilityError("enabled filter has no expression")
        return self._evaluate(asset, rule)

    @staticmethod
    def _read(asset: AssetConfig, field: str) -> float | str:
        if field == "name":
            return asset.name
        if field == "ticker":
            return asset.ticker
        namespace, _, key = field.partition(".")
        try:
            if namespace == "tags":
                return asset.tags[key]
            if namespace == "groups":
                return asset.groups[key]
        except KeyError as exc:
            raise EligibilityError(f"{asset.name}: missing filter field {field}") from exc
        raise EligibilityError(f"unknown field {field}")

    def _evaluate(self, asset: AssetConfig, rule: Expression) -> bool:
        if isinstance(rule, Junction):
            # Evaluate every branch: even a winning OR must not conceal a missing field.
            results = [self._evaluate(asset, child) for child in rule.rules]
            return all(results) if rule.op == FilterOp.AND else any(results)
        if isinstance(rule, Negation):
            return not self._evaluate(asset, rule.rule)
        actual = self._read(asset, rule.field)
        if isinstance(rule, TagMembership):
            return actual in rule.values
        return self._compare(actual, rule)

    @staticmethod
    def _compare(actual: float | str, rule: Comparison) -> bool:
        target = rule.value
        if rule.op == FilterOp.EQ:
            return actual == target
        if rule.op == FilterOp.NE:
            return actual != target
        if isinstance(actual, str) or isinstance(target, str):
            raise EligibilityError("ordering requires numeric exposure values")
        if rule.op == FilterOp.GE:
            return actual >= target
        if rule.op == FilterOp.GT:
            return actual > target
        if rule.op == FilterOp.LE:
            return actual <= target
        if rule.op == FilterOp.LT:
            return actual < target
        raise EligibilityError(f"unsupported comparison {rule.op}")
