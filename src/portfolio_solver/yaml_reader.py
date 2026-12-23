"""Safe YAML with duplicate-key checks before constructing a Python mapping."""

from collections.abc import Hashable
from datetime import date
from pathlib import Path

import yaml
from yaml.nodes import MappingNode, ScalarNode


class ConfigurationError(ValueError):
    """The run cannot safely use this configuration."""


class UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Hashable, object]:
        if not isinstance(node, MappingNode):
            raise ConfigurationError("expected a mapping")
        seen: set[str] = set()
        for key_node, _ in node.value:
            if not isinstance(key_node, ScalarNode):
                raise ConfigurationError("expected a string key")
            mark = key_node.start_mark
            where = f"line {mark.line + 1}" if mark is not None else "mapping"
            key = str(key_node.value)
            if key_node.tag == "tag:yaml.org,2002:timestamp":
                if date.fromisoformat(key).isoformat() != key:
                    raise ConfigurationError(f"{where}: use ISO dates YYYY-MM-DD")
            elif key_node.tag != "tag:yaml.org,2002:str":
                raise ConfigurationError(f"{where}: quote non-string keys, e.g. '70_30'")
            if key in seen:
                raise ConfigurationError(f"{where}: duplicate YAML key {key!r}")
            seen.add(key)
        return {str(k): v for k, v in super().construct_mapping(node, deep=deep).items()}


def read_mapping(path: Path) -> dict[str, object]:
    try:
        body = yaml.load(path.read_text(encoding="utf-8-sig"), Loader=UniqueKeyLoader)
        if not isinstance(body, dict):
            raise ConfigurationError("expected a mapping at document root")
        return dict(body)
    except (OSError, ValueError, yaml.YAMLError, OverflowError, RecursionError) as exc:
        raise ConfigurationError(f"{path}: {exc}") from exc
