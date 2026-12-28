from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml


def load_sources(path: Path) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if type(data) is not dict or type(data.get("sources")) is not list:
        raise ValueError(f"invalid sources catalog in {path}")
    return list(data["sources"])


def official_sources(sources: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in sources if s.get("official", True) is not False]


def fetched_sources(sources: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in official_sources(sources) if s.get("refresh") != "manual"]
