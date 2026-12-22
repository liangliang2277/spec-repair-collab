"""DAG node definitions and execution statuses."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any


class NodeStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    UPSTREAM_FAILED = "UPSTREAM_FAILED"


@dataclass
class DAGNode:
    id: str
    fn: Callable[[dict[str, Any]], Any]
    deps: tuple[str, ...] = ()
    when: Callable[[dict[str, Any]], bool] | None = None
    trigger_rule: str = "all_success"
    max_retries: int = 0
    base_delay: float = 0.1
    max_delay: float = 1.0


@dataclass
class NodeResult:
    id: str
    status: NodeStatus
    output: Any = None
    attempts: int = 0
    error: str | None = None
