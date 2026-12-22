"""DAG validation and synchronous execution engine."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .models import DAGNode, NodeResult, NodeStatus
from .retry import compute_backoff_delays


class DAGValidationError(Exception):
    pass


def validate_and_order(nodes: list[DAGNode]) -> list[DAGNode]:
    by_id = {n.id: n for n in nodes}
    for n in nodes:
        for d in n.deps:
            if d not in by_id:
                raise DAGValidationError(f"Unknown dependency {d}")
    return list(nodes)


def execute_dag(
    nodes: list[DAGNode],
    initial_context: dict[str, Any] | None = None,
    sleep_fn: Callable[[float], None] = lambda _d: None,
) -> dict[str, NodeResult]:
    ordered = validate_and_order(nodes)
    base_ctx = initial_context if initial_context is not None else {}
    results: dict[str, NodeResult] = {}

    for node in ordered:
        upstream_statuses = [results[d].status for d in node.deps]
        if node.trigger_rule == "all_success":
            if any(s != NodeStatus.SUCCESS for s in upstream_statuses):
                results[node.id] = NodeResult(id=node.id, status=NodeStatus.SKIPPED)
                continue

        ctx = dict(base_ctx)
        ctx["upstream"] = {d: results[d].output for d in node.deps}

        if node.when is not None and not node.when(ctx):
            results[node.id] = NodeResult(id=node.id, status=NodeStatus.SKIPPED)
            continue

        delays = compute_backoff_delays(node.max_retries, node.base_delay, node.max_delay)
        attempts = 0
        last_err: Exception | None = None
        for idx in range(node.max_retries + 1):
            if idx > 0:
                sleep_fn(delays[idx - 1])
            attempts += 1
            try:
                out = node.fn(ctx)
                results[node.id] = NodeResult(
                    id=node.id,
                    status=NodeStatus.SUCCESS,
                    output=out,
                    attempts=attempts,
                )
                last_err = None
                break
            except Exception as exc:  # noqa: BLE001
                last_err = exc

        if last_err is not None:
            results[node.id] = NodeResult(
                id=node.id,
                status=NodeStatus.FAILED,
                attempts=attempts,
                error=str(last_err),
            )

    return results
