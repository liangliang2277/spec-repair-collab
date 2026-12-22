"""Zero-API offline end-to-end test of the spec-repair workflow on OpenCollab."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from opencollab import OpenCollab
from opencollab.adapters.llm.types import LLMResponse, Usage

from spec_repair_collab.benchmarks import evaluate_workspace, load_benchmarks, materialize_workspace
from workflows.spec_repair import _ReadOnlyPythonProbe, snapshot_workspace_sha256, spec_repair

BENCHMARKS_DIR = Path(__file__).resolve().parent.parent / "benchmarks"

# A partial fix (still leaves min_duration > vs >= bug) followed by a complete fix on repair round 1.
PARTIAL_SCHEDULER = '''"""Half-open interval scheduler utilities."""

from __future__ import annotations

Interval = tuple[int, int]


def merge_intervals(intervals: list[Interval]) -> list[Interval]:
    valid = sorted((s, e) for s, e in intervals if s < e)
    if not valid:
        return []
    merged: list[Interval] = [valid[0]]
    for start, end in valid[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def subtract_intervals(base: list[Interval], busy: list[Interval]) -> list[Interval]:
    clean_base = merge_intervals(base)
    clean_busy = merge_intervals(busy)
    result: list[Interval] = []
    for b_start, b_end in clean_base:
        cur_start = b_start
        for u_start, u_end in clean_busy:
            if u_end <= cur_start:
                continue
            if u_start >= b_end:
                break
            if u_start > cur_start:
                result.append((cur_start, u_start))
            cur_start = max(cur_start, u_end)
        if cur_start < b_end:
            result.append((cur_start, b_end))
    return result


def find_free_slots(
    busy: list[Interval],
    window: Interval,
    min_duration: int,
) -> list[Interval]:
    w_start, w_end = window
    free = subtract_intervals([(w_start, w_end)], busy)
    return [(s, e) for s, e in free if (e - s) > min_duration]
'''

COMPLETE_SCHEDULER = PARTIAL_SCHEDULER.replace(
    "    w_start, w_end = window\n"
    "    free = subtract_intervals([(w_start, w_end)], busy)\n"
    "    return [(s, e) for s, e in free if (e - s) > min_duration]",
    "    w_start, w_end = window\n"
    "    if min_duration <= 0 or w_start >= w_end:\n"
    "        raise ValueError('invalid window or min_duration')\n"
    "    free = subtract_intervals([(w_start, w_end)], busy)\n"
    "    return [(s, e) for s, e in free if (e - s) >= min_duration]",
)


class ScriptedRepairModel:
    """Deterministic offline LLM driving Diagnoser -> Coder -> Reviewer -> Repair -> Reviewer."""

    def __init__(self) -> None:
        self.call_count = 0

    async def complete(self, messages, tools=None, **kwargs):
        self.call_count += 1
        user_msg = next((m["content"] for m in messages if m["role"] == "user"), "")
        has_tool_result = any(m["role"] == "tool" for m in messages)

        # 1. Diagnoser (structured_output)
        if "READ-ONLY Diagnoser" in user_msg:
            return LLMResponse(
                tool_calls=[
                    {
                        "id": f"diag-{self.call_count}",
                        "type": "function",
                        "function": {
                            "name": "structured_output",
                            "arguments": json.dumps(
                                {
                                    "root_causes": [
                                        "merge_intervals mutates input and skips adjacent merge",
                                        "find_free_slots misses validation and uses > instead of >=",
                                    ],
                                    "target_files": ["scheduler.py"],
                                    "repair_plan": [
                                        "Sort copy of valid intervals and merge with start <= prev_end",
                                        "Validate min_duration > 0 and w_start < w_end; filter with >=",
                                    ],
                                    "edge_cases": ["empty/inverted intervals", "exact min_duration"],
                                }
                            ),
                        },
                    }
                ],
                usage=Usage(120, 60),
                finish_reason="tool_calls",
            )

        # 2. Initial Coder (writes partial fix)
        if "You are the Coder in a multi-agent" in user_msg:
            if has_tool_result:
                return LLMResponse(content="Applied initial patch.", usage=Usage(80, 20), finish_reason="stop")
            return LLMResponse(
                tool_calls=[
                    {
                        "id": f"coder-{self.call_count}",
                        "type": "function",
                        "function": {
                            "name": "file_write",
                            "arguments": json.dumps(
                                {
                                    "path": "scheduler.py",
                                    "mode": "create",
                                    "overwrite": True,
                                    "content": PARTIAL_SCHEDULER,
                                }
                            ),
                        },
                    }
                ],
                usage=Usage(150, 90),
                finish_reason="tool_calls",
            )

        # 3. Adversarial Reviewer (REQUEST_CHANGES when verifier_ok=False, APPROVE when True)
        if "READ-ONLY Adversarial Reviewer" in user_msg:
            if "verifier_ok=True" in user_msg:
                payload = {
                    "verdict": "APPROVE",
                    "blocking_issues": [],
                    "edge_case_checks": ["exact min_duration", "validation", "no mutation"],
                    "summary": "All spec requirements and edge cases satisfied.",
                }
            else:
                payload = {
                    "verdict": "REQUEST_CHANGES",
                    "blocking_issues": [
                        "find_free_slots uses `>` instead of `>=` and lacks input validation."
                    ],
                    "edge_case_checks": ["exact min_duration failed"],
                    "summary": "Needs boundary fix and ValueError validation.",
                }
            return LLMResponse(
                tool_calls=[
                    {
                        "id": f"rev-{self.call_count}",
                        "type": "function",
                        "function": {
                            "name": "structured_output",
                            "arguments": json.dumps(payload),
                        },
                    }
                ],
                usage=Usage(100, 50),
                finish_reason="tool_calls",
            )

        # 4. Repair Coder (writes complete fix)
        if "Repair Coder (Round 1)" in user_msg:
            if has_tool_result:
                return LLMResponse(content="Fixed remaining boundary bugs.", usage=Usage(70, 20), finish_reason="stop")
            return LLMResponse(
                tool_calls=[
                    {
                        "id": f"rep-{self.call_count}",
                        "type": "function",
                        "function": {
                            "name": "file_write",
                            "arguments": json.dumps(
                                {
                                    "path": "scheduler.py",
                                    "mode": "create",
                                    "overwrite": True,
                                    "content": COMPLETE_SCHEDULER,
                                }
                            ),
                        },
                    }
                ],
                usage=Usage(130, 80),
                finish_reason="tool_calls",
            )

        return LLMResponse(content="done", usage=Usage(10, 5), finish_reason="stop")


async def test_spec_repair_end_to_end_offline(tmp_path):
    tasks = {t.task_id: t for t in load_benchmarks(BENCHMARKS_DIR)}
    task = tasks["01_interval_scheduler"]
    ws = materialize_workspace(task, tmp_path / "repo")
    artifacts = tmp_path / "artifacts"

    model = ScriptedRepairModel()
    oc = OpenCollab(ws, model="mock-offline", config={"max_output_tokens": 256})
    res = await oc.workflow(
        spec_repair,
        {
            "task": task.spec,
            "check_command": f"{sys.executable} -m pytest tests/ -q",
            "max_repair_rounds": 2,
            "allow_unisolated_shell": True,
        },
        llm=model,
        budget=50_000,
        artifacts=artifacts,
        trace=True,
    )

    assert res.ok, res.reason
    out = res.output
    assert out["delivery_ok"] is True
    assert out["verifier_ok"] is True
    assert out["review_verdict"] == "APPROVE"
    assert out["repair_rounds"] == 1
    assert out["adherent"] is True
    assert set(out["roles_participated"]) >= {"diagnoser", "coder", "reviewer", "repair"}

    # Confirm BOTH visible and held-out hidden tests pass!
    scores = evaluate_workspace(task, ws)
    assert scores["visible"]["ok"] is True
    assert scores["heldout"]["ok"] is True
    assert out["readonly_integrity_ok"] is True
    assert len(out["readonly_hash_checks"]) >= 3


async def test_python_probe_blocks_mutation_and_isolates_live_workspace(tmp_path):
    tasks = {t.task_id: t for t in load_benchmarks(BENCHMARKS_DIR)}
    task = tasks["01_interval_scheduler"]
    ws = materialize_workspace(task, tmp_path / "repo")
    before_digest = snapshot_workspace_sha256(ws)

    probe = _ReadOnlyPythonProbe(headless=False)
    outputs: list[str] = []

    async def probe_flow(ctx, _args):
        # 1. Legitimate read-only import & probe succeeds
        ok_out = await ctx.execute_verification(
            probe,
            {"code": "import scheduler; print('PROBE_RES:', scheduler.merge_intervals([(1, 3), (2, 4)]))"},
        )
        outputs.append(ok_out)
        # 2. Attempted write via pathlib / indirect open is blocked by PEP 578 audit hook + ephemeral copy
        bad_out = await ctx.execute_verification(
            probe,
            {
                "code": (
                    "from pathlib import Path\n"
                    "Path('scheduler.py').write_text('CORRUPTED')\n"
                    "Path('new_evil.txt').write_text('EVIL')\n"
                )
            },
        )
        outputs.append(bad_out)
        return outputs

    oc = OpenCollab(ws, model="mock-offline")
    res = await oc.workflow(probe_flow, trace=False)
    assert res.ok, res.reason
    assert "PROBE_RES: [(1, 4)]" in outputs[0]
    assert "PermissionError" in outputs[1]
    # Live workspace digest is 100% unchanged!
    assert snapshot_workspace_sha256(ws) == before_digest
    assert not (ws / "new_evil.txt").exists()


async def test_empty_review_is_rejected_not_approved(tmp_path):
    """If Reviewer fails to emit structured_output (review is None), delivery_ok MUST be False."""
    tasks = {t.task_id: t for t in load_benchmarks(BENCHMARKS_DIR)}
    task = tasks["01_interval_scheduler"]
    ws = materialize_workspace(task, tmp_path / "repo")

    class MissingReviewModel(ScriptedRepairModel):
        async def complete(self, messages, tools=None, **kwargs):
            user_msg = next((m["content"] for m in messages if m["role"] == "user"), "")
            if "You are the Coder in a multi-agent" in user_msg:
                if any(m["role"] == "tool" for m in messages):
                    return LLMResponse(content="Done.", usage=Usage(50, 20), finish_reason="stop")
                return LLMResponse(
                    tool_calls=[
                        {
                            "id": "coder-complete",
                            "type": "function",
                            "function": {
                                "name": "file_write",
                                "arguments": json.dumps(
                                    {
                                        "path": "scheduler.py",
                                        "mode": "create",
                                        "overwrite": True,
                                        "content": COMPLETE_SCHEDULER,
                                    }
                                ),
                            },
                        }
                    ],
                    usage=Usage(100, 60),
                    finish_reason="tool_calls",
                )
            if "READ-ONLY Adversarial Reviewer" in user_msg:
                # Returns plain prose without calling structured_output -> review becomes None
                return LLMResponse(content="Looks fine to me.", usage=Usage(40, 10), finish_reason="stop")
            return await super().complete(messages, tools=tools, **kwargs)

    oc = OpenCollab(ws, model="mock-offline", config={"max_output_tokens": 256})
    res = await oc.workflow(
        spec_repair,
        {
            "task": task.spec,
            "check_command": f"{sys.executable} -m pytest tests/ -q",
            "max_repair_rounds": 0,
            "allow_unisolated_shell": True,
        },
        llm=MissingReviewModel(),
        budget=50_000,
        trace=False,
    )
    assert res.ok, res.reason
    out = res.output
    assert out["verifier_ok"] is True
    assert out["review"] is None
    assert out["review_verdict"] is None
    assert out["delivery_ok"] is False
