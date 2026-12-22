"""Top-level config loading pipeline."""

from __future__ import annotations

from typing import Any

from .interpolate import interpolate_config
from .merge import deep_merge


def load_config(
    layers: list[dict[str, Any]],
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for layer in layers:
        merged = deep_merge(merged, layer)
    return interpolate_config(merged, env=env)
