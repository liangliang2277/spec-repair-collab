"""Unit tests for cost estimation and OpenCollab trace Adherence auditing."""

from __future__ import annotations

import json

from spec_repair_collab.metrics import compute_adherence_from_trace, estimate_cost_usd


def test_estimate_cost_usd_known_model():
    cost = estimate_cost_usd("gpt-4o-mini", 10_000, prompt_tokens=8_000, completion_tokens=2_000)
    assert cost == round((8000 * 0.15 + 2000 * 0.60) / 1_000_000, 6)


def test_adherence_passes_when_all_roles_respect_boundaries(tmp_path):
    trace = tmp_path / "orchestration.jsonl"
    records = [
        {"step": 1, "step_type": "agent_start", "payload": {"label": "diagnoser", "tool": "file_read"}},
        {"step": 2, "step_type": "agent_start", "payload": {"label": "coder", "tool": "file_write"}},
        {"step": 3, "step_type": "agent_start", "payload": {"label": "reviewer", "tool": "git_diff"}},
    ]
    trace.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    audit = compute_adherence_from_trace(trace)
    assert audit["adherent"] is True
    assert audit["readonly_violations"] == 0
    assert audit["missing_roles"] == []


def test_adherence_flags_readonly_violation(tmp_path):
    trace = tmp_path / "orchestration.jsonl"
    records = [
        {"step": 1, "step_type": "tool_call", "payload": {"label": "diagnoser", "tool": "file_write"}},
        {"step": 2, "step_type": "tool_call", "payload": {"label": "coder", "tool": "file_write"}},
        {"step": 3, "step_type": "tool_call", "payload": {"label": "reviewer", "tool": "git_diff"}},
    ]
    trace.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    audit = compute_adherence_from_trace(trace)
    assert audit["adherent"] is False
    assert audit["readonly_violations"] == 1
