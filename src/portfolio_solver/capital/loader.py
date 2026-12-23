"""Small, independent loader for the capital preview. No file writes."""

from pathlib import Path

import yaml
from pydantic import ValidationError
from yaml.nodes import MappingNode, Node

from portfolio_solver.dto.capital import CapitalConfig


class _UniqueSafeLoader(yaml.SafeLoader):
    def construct_mapping(self, node: Node, deep: bool = False) -> dict[str, object]:
        if not isinstance(node, MappingNode):
            raise ValueError("expected a YAML mapping")
        result: dict[str, object] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            mark = key_node.start_mark
            location = f"line {mark.line + 1}" if mark is not None else "mapping"
            if not isinstance(key, str):
                raise ValueError(f"{location}: quote non-string YAML keys")
            if key in result:
                raise ValueError(f"{location}: duplicate key {key!r}")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def read_mapping(path: Path) -> dict[str, object]:
    try:
        data: object = yaml.load(path.read_text(encoding="utf-8-sig"), Loader=_UniqueSafeLoader)
        if not isinstance(data, dict):
            raise ValueError("expected a mapping at document root")
        return data
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise ValueError(f"{path}: {exc}") from exc


def read_section(path: Path, name: str) -> object:
    data = read_mapping(path)
    if set(data) != {name}:
        raise ValueError(f"{path}: expected exactly one top-level section: {name}")
    return data[name]


def load_capital_config(
    directory: Path,
    *,
    portfolio: Path | None = None,
    constraints: Path | None = None,
) -> CapitalConfig:
    portfolio_path = portfolio or directory / "portfolio.yaml"
    constraints_path = constraints or directory / "constraints.yaml"
    try:
        return CapitalConfig.model_validate(
            {
                "portfolio": read_section(portfolio_path, "portfolio"),
                "constraints": read_section(constraints_path, "constraints"),
            }
        )
    except ValidationError as exc:
        raise ValueError(f"{portfolio_path} and {constraints_path}: {exc}") from exc
