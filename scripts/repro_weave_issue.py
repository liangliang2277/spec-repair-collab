"""Deterministic, zero-API reproduction of OpenCollab Weave partial-progress blindness.

Issue summary:
    In `opencollab.builtin_workflows.weave`, `WeaveAdapter.verify()` populates
    `WeaveCheck.progress_markers` ONLY with commands whose `row["ok"]` is True:

        progress_markers = tuple(row["command"] for row in rows if row["ok"])

    For any pytest check command containing multiple tests (e.g. `python -m pytest tests/ -q`),
    Weave already appends `-rap` so pytest prints every individual `PASSED <nodeid>` line even
    when other tests fail. However, `row["ok"]` stays False until ALL tests pass, so
    `progress_markers` stays empty `()` across every partial repair round.

    Consequently, `WeaveAdapter.improved(before, after)` returns False on every partial-fix
    round, causing `stagnant_round_limit` (default=2) to prematurely abort repair with
    `repair_stop_reason="rounds_without_observable_progress"` BEFORE `max_repair_rounds` (default=3)
    can finish — even when every round monotonically fixes real tests (1/4 -> 2/4 -> 3/4 -> 4/4).

Usage:
    /root/opencollab-venv/bin/python scripts/repro_weave_issue.py --json-out results/weave_repro_before.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Any

from opencollab import OpenCollab
from opencollab.adapters.llm.types import LLMResponse, Usage
from opencollab.builtin_workflows import WeaveAdapter, WeaveConfig, WeaveGroup, run_weave
from opencollab.tools import builtin_tools

TEST_SUITE = """\
from calc import add, sub, mul, div

def test_add():
    assert add(2, 3) == 5

def test_sub():
    assert sub(5, 3) == 2

def test_mul():
    assert mul(3, 4) == 12

def test_div():
    assert div(10, 2) == 5
"""

# Code snapshots for each scenario:
# Stage 0: 1/4 passing (only add)
CODE_1_OF_4 = (
    "def add(a, b): return a + b\n"
    "def sub(a, b): return 0\n"
    "def mul(a, b): return 0\n"
    "def div(a, b): return 0\n"
)
# Stage 1: 2/4 passing (add, sub)
CODE_2_OF_4 = (
    "def add(a, b): return a + b\n"
    "def sub(a, b): return a - b\n"
    "def mul(a, b): return 0\n"
    "def div(a, b): return 0\n"
)
# Stage 2: 3/4 passing (add, sub, mul)
CODE_3_OF_4 = (
    "def add(a, b): return a + b\n"
    "def sub(a, b): return a - b\n"
    "def mul(a, b): return a * b\n"
    "def div(a, b): return 0\n"
)
# Stage 3: 4/4 passing (all)
CODE_4_OF_4 = (
    "def add(a, b): return a + b\n"
    "def sub(a, b): return a - b\n"
    "def mul(a, b): return a * b\n"
    "def div(a, b): return a / b\n"
)
# Oscillation alt: 1/4 passing (only sub, add broken)
CODE_ONLY_SUB = (
    "def add(a, b): return 0\n"
    "def sub(a, b): return a - b\n"
    "def mul(a, b): return 0\n"
    "def div(a, b): return 0\n"
)


class ScriptedSequenceModel:
    """Writes one predetermined `calc.py` revision per fresh Weave session."""

    def __init__(self, revisions: list[str]) -> None:
        self.revisions = revisions
        self.session_index = -1
        self.call_count = 0

    async def complete(self, messages, tools=None, **kwargs):
        self.call_count += 1
        if any(m["role"] == "tool" for m in messages):
            return LLMResponse(content="updated calc.py", usage=Usage(20, 10), finish_reason="stop")
        self.session_index += 1
        idx = min(self.session_index, len(self.revisions) - 1)
        return LLMResponse(
            tool_calls=[
                {
                    "id": f"call-{self.call_count}",
                    "type": "function",
                    "function": {
                        "name": "file_write",
                        "arguments": json.dumps(
                            {
                                "path": "calc.py",
                                "mode": "create",
                                "overwrite": True,
                                "content": self.revisions[idx],
                            }
                        ),
                    },
                }
            ],
            usage=Usage(30, 15),
            finish_reason="tool_calls",
        )


async def run_scenario(name: str, revisions: list[str]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"weave_repro_{name}_") as tmp:
        ws = Path(tmp)
        (ws / "tests").mkdir()
        (ws / "tests" / "test_calc.py").write_text(TEST_SUITE, encoding="utf-8")
        (ws / "calc.py").write_text(CODE_1_OF_4, encoding="utf-8")

        model = ScriptedSequenceModel(revisions)
        check_cmd = f"{shlex.quote(sys.executable)} -m pytest tests/test_calc.py -q"
        adapter = WeaveAdapter(
            check_commands=[check_cmd],
            tools=list(builtin_tools("file_read", "file_write", headless=False)),
        )
        config = WeaveConfig(
            main_budget=20_000,
            max_steps=10,
            max_repair_rounds=3,
            stagnant_round_limit=2,
            output_reserve_tokens=128,
            cleanup_seconds=0.5,
        )
        groups = [WeaveGroup(id="calc", prompt="Implement add, sub, mul, div in calc.py.")]

        async def flow(ctx, _args):
            return await run_weave(ctx, groups, config=config, adapter=adapter)

        oc = OpenCollab(ws, model="offline-repro", config={"max_output_tokens": 128})
        res = await oc.workflow(flow, llm=model, budget=20_000, limit_mode="explicit", trace=False, timeout=60)
        assert res.ok, res.reason
        out = res.output
        rounds = out["repair_rounds"]
        return {
            "scenario": name,
            "delivery_ok": out["delivery_ok"],
            "repair_stop_reason": out["repair_stop_reason"],
            "repair_rounds_executed": len(rounds),
            "observable_progress_per_round": [r.get("observable_progress") for r in rounds],
            "stagnant_counts_per_round": [r.get("stagnant_rounds") for r in rounds],
            "final_progress_markers": list(out["verification"]["progress_markers"]),
            "total_tokens": out["total_tokens"],
        }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    scenarios = [
        ("incremental_repair_1_to_4", [CODE_1_OF_4, CODE_2_OF_4, CODE_3_OF_4, CODE_4_OF_4]),
        ("true_stagnation_1_1_1", [CODE_1_OF_4, CODE_1_OF_4, CODE_1_OF_4, CODE_1_OF_4]),
        ("oscillation_add_vs_sub", [CODE_1_OF_4, CODE_ONLY_SUB, CODE_1_OF_4, CODE_ONLY_SUB]),
    ]
    report = []
    for name, revs in scenarios:
        row = await run_scenario(name, revs)
        report.append(row)
        print(json.dumps(row, indent=2, ensure_ascii=False))

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved reproduction report to {args.json_out}")


if __name__ == "__main__":
    asyncio.run(main())
