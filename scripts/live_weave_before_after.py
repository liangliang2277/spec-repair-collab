"""Live LLM Before/After verification of the Weave node-level pytest progress fix.

Compares:
  - `before` (Upstream OpenCollab v0.9.6 command-level progress_markers only)
  - `after`  (Our fix: pytest `-rap` node-level progress_markers + cardinality guard)

under realistic step-bounded repair sessions (`max_steps=3`, `repair_steps=3`,
`max_repair_rounds=3`, `stagnant_round_limit=2`) on a 4-file buggy package verified by
one pytest command (`python -m pytest tests/ -q`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shlex
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from opencollab import OpenCollab
from opencollab.builtin_workflows import WeaveAdapter, WeaveCheck, WeaveConfig, WeaveGroup, run_weave
from opencollab.builtin_workflows.weave._execution import _verify_commands
from opencollab.tools import builtin_tools


class _SingleWritePerSessionTool:
    """Wraps `file_write` so each repair session commits one focused module fix."""

    def __init__(self, delegate: Any) -> None:
        self._delegate = delegate
        self._written = False
        self.name = delegate.name
        self.description = delegate.description
        self.parameters = delegate.parameters
        self.default_timeout = getattr(delegate, "default_timeout", 30.0)
        self.disable_outer_timeout = getattr(delegate, "disable_outer_timeout", False)

    def to_openai_schema(self) -> dict[str, Any]:
        return self._delegate.to_openai_schema()

    async def execute_with_runtime(self, params: dict[str, Any], runtime: Any) -> str:
        if self._written:
            return "Session patch quota reached (1 file write per repair round); stop and let verification run."
        self._written = True
        return await self._delegate.execute_with_runtime(params, runtime)


def _one_file_per_round_tools() -> list[Any]:
    raw = builtin_tools("file_read", "file_write", headless=False)
    return [_SingleWritePerSessionTool(t) if t.name == "file_write" else t for t in raw]


class UpstreamV096WeaveAdapter(WeaveAdapter):
    """Exact upstream v0.9.6 behavior: command-level progress_markers only."""

    async def verify(self, ctx, targets, seconds) -> WeaveCheck:
        report = await _verify_commands(ctx, self.check_commands, seconds)
        rows = report["checks"]
        return WeaveCheck(
            report["ok"],
            report["executed"],
            report,
            tuple(
                row["command"]
                for row in rows
                if row["executed"]
                and not row["ok"]
                and (
                    row.get("exit_code") not in {0, 5}
                    or (
                        row.get("matched") is False
                        and (row.get("exit_code") != 5 or not row.get("test_records"))
                    )
                )
            ),
            tuple(row["command"] for row in rows if row["ok"]),
        )

    def improved(self, before: WeaveCheck, after: WeaveCheck) -> bool:
        return after.passed or bool(set(after.progress_markers) - set(before.progress_markers))


def _seed_four_file_repo(ws: Path) -> None:
    pkg = ws / "ops"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "op_a.py").write_text("def clamp_range(x, lo, hi):\n    return max(lo, x)\n", encoding="utf-8")
    (pkg / "op_b.py").write_text("def safe_mean(nums):\n    return sum(nums) / len(nums)\n", encoding="utf-8")
    (pkg / "op_c.py").write_text("def rotate_left(items, k):\n    return items[k:] + items[:k]\n", encoding="utf-8")
    (pkg / "op_d.py").write_text("def rle_encode(s):\n    return [(c, 1) for c in s]\n", encoding="utf-8")

    tests = ws / "tests"
    tests.mkdir()
    (tests / "test_ops.py").write_text(
        "import pytest\n"
        "from ops.op_a import clamp_range\n"
        "from ops.op_b import safe_mean\n"
        "from ops.op_c import rotate_left\n"
        "from ops.op_d import rle_encode\n\n"
        "def test_clamp():\n"
        "    assert clamp_range(15, 0, 10) == 10\n"
        "    assert clamp_range(-5, 0, 10) == 0\n\n"
        "def test_safe_mean():\n"
        "    assert safe_mean([2, 4, 6]) == 4.0\n"
        "    with pytest.raises(ValueError):\n"
        "        safe_mean([])\n\n"
        "def test_rotate_left():\n"
        "    assert rotate_left([], 3) == []\n"
        "    assert rotate_left([1, 2, 3], 5) == [3, 1, 2]\n\n"
        "def test_rle_encode():\n"
        "    assert rle_encode('') == []\n"
        "    assert rle_encode('aaabbc') == [('a', 3), ('b', 2), ('c', 1)]\n",
        encoding="utf-8",
    )


async def run_one(variant: str, repeat_idx: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"live_weave_{variant}_r{repeat_idx}_") as tmp:
        ws = Path(tmp)
        _seed_four_file_repo(ws)
        check_cmd = f"{shlex.quote(sys.executable)} -m pytest tests/test_ops.py -q"
        adapter_cls = UpstreamV096WeaveAdapter if variant == "before_v096" else WeaveAdapter
        adapter = adapter_cls(check_commands=[check_cmd])
        adapter.tools = lambda _phase: _one_file_per_round_tools()
        config = WeaveConfig(
            main_budget=60_000,
            max_steps=6,
            repair_steps=6,
            max_repair_rounds=3,
            stagnant_round_limit=2,
        )
        prompt = (
            "Fix the 4 modules in `ops/` (`op_a.py`, `op_b.py`, `op_c.py`, `op_d.py`) so all tests in "
            "`tests/test_ops.py` pass (`safe_mean([])` must raise `ValueError`, `rotate_left` handles empty "
            "and `k >= len(items)`, `clamp_range` clamps both bounds, `rle_encode` groups consecutive runs). "
            "Write file fixes directly with `file_write`."
        )
        groups = [WeaveGroup(id="ops", prompt=prompt)]

        async def flow(ctx, _args):
            return await run_weave(ctx, groups, config=config, adapter=adapter)

        t0 = time.monotonic()
        oc = OpenCollab(ws)
        res = await oc.workflow(flow, budget=80_000, trace=False, timeout=240)
        elapsed = round(time.monotonic() - t0, 3)
        out = res.output if isinstance(res.output, dict) else {}
        rounds = out.get("repair_rounds", [])
        return {
            "variant": variant,
            "repeat": repeat_idx,
            "model": oc.configuration.get("model"),
            "delivery_ok": out.get("delivery_ok", False),
            "repair_stop_reason": out.get("repair_stop_reason"),
            "repair_rounds_executed": len(rounds),
            "observable_progress": [r.get("observable_progress") for r in rounds],
            "final_markers_count": len(out.get("verification", {}).get("progress_markers", [])),
            "total_tokens": out.get("total_tokens", 0),
            "elapsed_seconds": elapsed,
        }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "results" / "weave_live_deepseek_ablation.json",
    )
    args = parser.parse_args()

    rows = []
    for rep in range(1, args.repeats + 1):
        for variant in ("before_v096", "after_fix"):
            print(f"[LIVE WEAVE] variant={variant} repeat={rep}/{args.repeats}", flush=True)
            row = await run_one(variant, rep)
            rows.append(row)
            print(
                f"  -> delivery_ok={row['delivery_ok']} stop={row['repair_stop_reason']} "
                f"rounds={row['repair_rounds_executed']} progress={row['observable_progress']} "
                f"tok={row['total_tokens']} t={row['elapsed_seconds']}s",
                flush=True,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
