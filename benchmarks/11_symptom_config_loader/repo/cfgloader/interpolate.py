"""Config variable interpolation. See DESIGN.md."""

from __future__ import annotations

import re
from typing import Any


class ConfigError(Exception):
    pass


class ConfigCycleError(ConfigError):
    pass


_REF_RE = re.compile(r"\$\{([^}]+)\}")


def interpolate_config(root: dict[str, Any], env: dict[str, str] | None = None) -> dict[str, Any]:
    env_map = env or {}

    def _lookup(expr: str) -> Any:
        if expr.startswith("ENV:"):
            var = expr[4:]
            if var not in env_map:
                raise ConfigError(f"Missing env var {var}")
            return env_map[var]
        cur: Any = root
        for part in expr.split("."):
            if not isinstance(cur, dict) or part not in cur:
                raise ConfigError(f"Missing config key {expr}")
            cur = cur[part]
        return cur

    def _walk(val: Any) -> Any:
        if isinstance(val, dict):
            return {k: _walk(v) for k, v in val.items()}
        if isinstance(val, str):
            return _REF_RE.sub(lambda m: str(_lookup(m.group(1))), val)
        return val

    return _walk(root)
