"""Prevent the root pytest invocation from collecting isolated SMED tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

_SMED_DIR = Path(__file__).resolve().parent


def pytest_ignore_collect(collection_path: Path, config: Any) -> bool | None:
    """Ignore this directory when pytest is rooted outside tools/smed."""
    if Path(config.rootpath).resolve() != _SMED_DIR:
        return True
    return None
