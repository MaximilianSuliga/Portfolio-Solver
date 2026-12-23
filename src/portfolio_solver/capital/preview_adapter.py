"""Read only the metadata needed by the standalone preview.

In the application, pass the existing registry and filter results straight to
preview_capital. Do not run a second eligibility pass in production.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, StrictBool, StrictFloat, StrictStr, model_validator

from portfolio_solver.dto.capital import Name

from .loader import read_mapping, read_section


class _Asset(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="allow")
    name: Name
    ticker: Name
    groups: dict[Name, StrictFloat]
    tags: dict[Name, StrictStr]


class _Group(BaseModel):
    assets: list[_Asset]


class _DepositIdentity(BaseModel):
    name: Name


class _Deposit(BaseModel):
    use_as_investable_asset: StrictBool
    asset: _DepositIdentity | None = None


class _Op(StrEnum):
    EQ = "=="
    NE = "!="
    GT = ">"
    GE = ">="
    LT = "<"
    LE = "<="
    IN = "in"
    AND = "and"
    OR = "or"
    NOT = "not"


class _Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    op: _Op
    field: Name | None = None
    value: StrictFloat | StrictStr | None = None
    values: list[StrictStr] | None = None
    rules: list[_Rule] | None = None
    rule: _Rule | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> Self:
        keys = self.model_fields_set - {"op"}
        if self.op in (_Op.AND, _Op.OR):
            if keys != {"rules"} or not self.rules:
                raise ValueError("and/or require a nonempty rules list")
        elif self.op == _Op.NOT:
            if keys != {"rule"} or self.rule is None:
                raise ValueError("not requires one rule")
        elif self.op == _Op.IN:
            if (
                keys != {"field", "values"}
                or not self.values
                or not self.field
                or not self.field.startswith("tags.")
                or not self.field[5:]
            ):
                raise ValueError("in requires a tag and a nonempty values list")
        else:
            if keys != {"field", "value"} or not self.field or self.value is None:
                raise ValueError("a comparison needs a field and value")
            if self.field.startswith("groups.") and self.field[7:]:
                if not isinstance(self.value, float):
                    raise ValueError("group comparison requires a number")
            elif self.field in ("name", "ticker") or (
                self.field.startswith("tags.") and self.field[5:]
            ):
                if self.op not in (_Op.EQ, _Op.NE) or not isinstance(self.value, str):
                    raise ValueError("text comparison requires == or != and a string")
            else:
                raise ValueError(f"unsupported filter field: {self.field}")
        return self

    def matches(self, asset: _Asset) -> bool:
        if self.rules is not None:
            # Evaluate every branch: a missing field is an error even inside an OR.
            results = [rule.matches(asset) for rule in self.rules]
            return all(results) if self.op == _Op.AND else any(results)
        if self.rule is not None:
            return not self.rule.matches(asset)
        if self.field is None:
            raise ValueError("missing field")
        actual: str | float
        try:
            if self.field == "name":
                actual = asset.name
            elif self.field == "ticker":
                actual = asset.ticker
            elif self.field.startswith("tags."):
                actual = asset.tags[self.field[5:]]
            else:
                actual = asset.groups[self.field[7:]]
        except KeyError as exc:
            raise ValueError(f"{asset.name}: missing filter field {self.field}") from exc
        if self.op == _Op.IN:
            return actual in (self.values or [])
        if self.op == _Op.EQ:
            return actual == self.value
        if self.op == _Op.NE:
            return actual != self.value
        if isinstance(actual, float) and isinstance(self.value, float):
            if self.op == _Op.GT:
                return actual > self.value
            if self.op == _Op.GE:
                return actual >= self.value
            if self.op == _Op.LT:
                return actual < self.value
            if self.op == _Op.LE:
                return actual <= self.value
        raise ValueError("unsupported comparison")


class _Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool
    expression: _Rule | None = None

    @model_validator(mode="after")
    def check_enabled(self) -> Self:
        if self.enabled and self.expression is None:
            raise ValueError("an enabled filter requires an expression")
        return self


@dataclass(frozen=True, slots=True)
class PreviewRegistry:
    configured: frozenset[str]
    eligible: frozenset[str]
    categories: frozenset[str]
    notices: tuple[str, ...]


def read_preview_registry(directory: Path, *, filter_path: Path | None = None) -> PreviewRegistry:
    filter_file = filter_path or directory / "asset_filter.yaml"
    rule = _Filter.model_validate(read_section(filter_file, "asset_filter"))
    blocks = read_mapping(directory / "asset_groups.yaml")
    deposit = _Deposit.model_validate(
        read_mapping(directory / "overnight_deposit.yaml").get("overnight_deposit")
    )
    by_name: dict[str, _Asset] = {}
    tickers: dict[str, list[str]] = {}
    notices: list[str] = []
    for label, block in blocks.items():
        if label == "pydata_source":
            continue
        for asset in _Group.model_validate(block).assets:
            if asset.name in by_name:
                if by_name[asset.name] != asset:
                    raise ValueError(f"conflicting metadata for {asset.name}")
                notices.append(f"{label}: duplicate {asset.ticker} counted once")
                continue
            by_name[asset.name] = asset
            tickers.setdefault(asset.ticker, []).append(asset.name)

    conflicts = [(ticker, names) for ticker, names in tickers.items() if len(names) > 1]
    if len(conflicts) == 1:
        ticker, names = conflicts[0]
        raise ValueError(f"conflicting names for ticker {ticker}: {', '.join(names)}")
    if conflicts:
        details = "; ".join(f"{ticker}: {', '.join(names)}" for ticker, names in conflicts)
        raise ValueError(f"conflicting names for tickers: {details}")

    configured = set(by_name)
    eligible: set[str] = set()
    categories = {key for a in by_name.values() for key in a.groups}
    for asset in by_name.values():
        missing = categories.difference(asset.groups)
        if missing:
            raise ValueError(f"{asset.name}: missing exposure fields {sorted(missing)}")
        if not rule.enabled or (rule.expression is not None and rule.expression.matches(asset)):
            eligible.add(asset.name)

    if deposit.use_as_investable_asset:
        proxy = deposit.asset.name if deposit.asset else "Overnight_Deposit"
        if proxy in configured:
            raise ValueError(f"generated deposit name conflicts with {proxy}")
        configured.add(proxy)
        eligible.add(proxy)
        notices.append(f"{proxy}: generated asset, exempt from metadata filtering")
    return PreviewRegistry(
        frozenset(configured), frozenset(eligible), frozenset(categories), tuple(notices)
    )
