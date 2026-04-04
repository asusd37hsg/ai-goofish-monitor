"""
Persistence helpers for discovery config stored in `config.json`.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DISCOVERY_KEY = "discovery"


def _read_config_document(path: Path) -> dict[str, Any] | list[Any] | None:
    if not path.exists():
        return None

    content = path.read_text(encoding="utf-8").strip()
    if not content:
        return None

    document = json.loads(content)
    if document is None:
        return None
    if isinstance(document, dict):
        return dict(document)
    if isinstance(document, list):
        return list(document)
    raise ValueError(f"配置文件 {path} 的根节点必须是 JSON 对象或数组。")


def _write_config_document(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_discovery_config_payload(config_file: str = "config.json") -> dict[str, Any] | None:
    path = Path(config_file)
    document = _read_config_document(path)
    if document is None or not isinstance(document, dict):
        return None

    payload = document.get(DISCOVERY_KEY)
    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise ValueError(f"配置文件 {path} 中的 `{DISCOVERY_KEY}` 必须是对象。")
    return dict(payload)


def save_discovery_config_payload(
    payload: dict[str, Any],
    config_file: str = "config.json",
) -> None:
    path = Path(config_file)
    document = _read_config_document(path)
    if not isinstance(document, dict):
        document = {}
    document[DISCOVERY_KEY] = dict(payload)
    _write_config_document(path, document)
