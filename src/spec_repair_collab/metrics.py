"""Metrics, cost estimation, and OpenCollab trace Adherence auditing."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Default pricing table (USD per 1M tokens: input, output).
# Used for reproducible cost estimation across models; can be overridden via CLI/config.
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "openai/gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "openai/gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "qwen-plus": (0.40, 1.20),
    "glm-4-flash": (0.00, 0.00),
    "mock-offline": (0.00, 0.00),
}


def estimate_cost_usd(
    model: str,
    total_tokens: int,
    *,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    input_ratio: float = 0.75,
) -> float:
    """Estimate USD cost for a run given model name and token counts."""
    normalized = model.strip().lower()
    in_price, out_price = MODEL_PRICING_PER_1M.get(normalized, (0.50, 1.50))
    if prompt_tokens is None or completion_tokens is None:
        prompt_tokens = int(round(total_tokens * input_ratio))
        completion_tokens = max(0, total_tokens - prompt_tokens)
    cost = (prompt_tokens * in_price + completion_tokens * out_price) / 1_000_000.0
    return round(cost, 6)


@dataclass
class RunMetrics:
    task_id: str
    mode: str
    repeat_idx: int
    model: str
    visible_passed: bool
    heldout_passed: bool
    heldout_pass_count: int
    heldout_total_count: int
    elapsed_seconds: float
    total_tokens: int
    estimated_cost_usd: float
    repair_rounds: int = 0
    adherent: bool | None = None
    roles_participated: list[str] = field(default_factory=list)
    status: str = "completed"
    stop_reason: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_adherence_from_trace(
    trace_path: Path,
    required_roles: tuple[str, ...] = ("diagnoser", "coder", "reviewer"),
) -> dict[str, Any]:
    """Audit an OpenCollab JSONL trace for workflow role participation & refusals.

    Checks:
    - Every required role participated (at least one recorded step or label).
    - No read-only role invoked a mutating tool (`file_write`, `apply_patch`, `bash`).
    - Counts budget refusals or undeclared edge refusals recorded by OpenCollab.
    """
    if not trace_path.exists():
        return {
            "trace_found": False,
            "adherent": False,
            "roles_seen": [],
            "missing_roles": list(required_roles),
            "readonly_violations": 0,
            "refusals": 0,
            "total_records": 0,
        }

    readonly_roles = {"diagnoser", "reviewer", "analyst", "planner"}
    mutating_tools = {"file_write", "apply_patch", "bash"}
    roles_seen: set[str] = set()
    readonly_violations = 0
    refusals = 0
    total_records = 0

    for raw in trace_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        total_records += 1
        step_type = str(rec.get("step_type") or rec.get("type") or "")
        payload = rec.get("payload") if isinstance(rec.get("payload"), dict) else rec
        label = str(
            rec.get("role")
            or payload.get("role")
            or payload.get("label")
            or ""
        ).strip().lower()
        base_role = label.split(":", 1)[0].split("-", 1)[0] if label else ""
        if base_role:
            roles_seen.add(base_role)

        if "refusal" in step_type or "denied" in step_type:
            refusals += 1

        tool_name = str(payload.get("tool") or payload.get("tool_name") or "").lower()
        if base_role in readonly_roles and tool_name in mutating_tools:
            readonly_violations += 1

    missing = [r for r in required_roles if r not in roles_seen]
    adherent = (len(missing) == 0) and (readonly_violations == 0)
    return {
        "trace_found": True,
        "adherent": adherent,
        "roles_seen": sorted(roles_seen),
        "missing_roles": missing,
        "readonly_violations": readonly_violations,
        "refusals": refusals,
        "total_records": total_records,
    }
