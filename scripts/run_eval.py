"""Unified experiment runner comparing Single2 baseline vs Spec-Repair vs Weave on OpenCollab.

Usage (inside WSL with OpenCollab venv):
    PYTHONPATH=src /root/opencollab-venv/bin/python scripts/run_eval.py \
        --modes single spec_repair \
        --repeats 3 \
        --budget 80000 \
        --output results/eval_results.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from opencollab import OpenCollab
from opencollab.tools import evidence_tools

# Allow importing local workflow module without installing package globally.
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from spec_repair_collab.benchmarks import (  # noqa: E402
    BenchmarkTask,
    evaluate_workspace,
    load_benchmarks,
    materialize_workspace,
)
from spec_repair_collab.metrics import (  # noqa: E402
    RunMetrics,
    compute_adherence_from_trace,
    estimate_cost_usd,
)
from workflows.spec_repair import spec_repair  # noqa: E402


async def run_simple_oneshot_baseline(
    task: BenchmarkTask,
    workspace: Path,
    artifacts_dir: Path,
    *,
    budget: int,
    timeout: float,
    model: str | None,
) -> dict[str, Any]:
    """Simple single-pass baseline: read + patch tools only (no iterative bash test loop)."""
    from opencollab.tools import builtin_tools

    oc = OpenCollab(workspace, model=model)
    tools = list(
        builtin_tools(
            "file_read",
            "file_write",
            "apply_patch",
            "grep",
            "git_diff",
            headless=False,
        )
    )
    prompt = (
        "Fix all bugs in this repository so that it fully satisfies the specification below. "
        "Inspect the code and apply your patch cleanly in one pass (do NOT modify existing tests).\n\n"
        f"## Specification\n{task.spec}\n"
    )
    t0 = time.monotonic()
    result = await oc.agent(
        prompt,
        tools=tools,
        budget=budget,
        max_steps=6,
        timeout=timeout,
        artifacts=artifacts_dir,
        trace=True,
    )
    elapsed = time.monotonic() - t0
    return {
        "status": result.status,
        "stop_reason": result.reason,
        "tokens": int(getattr(result, "tokens", 0) or 0),
        "elapsed_seconds": round(elapsed, 3),
        "repair_rounds": 0,
        "adherent": None,
        "roles_participated": ["simple_oneshot"],
        "effective_model": oc.configuration.get("model"),
    }


async def run_single_baseline(
    task: BenchmarkTask,
    workspace: Path,
    artifacts_dir: Path,
    *,
    budget: int,
    max_steps: int,
    timeout: float,
    model: str | None,
) -> dict[str, Any]:
    """Run OpenCollab's built-in Single2 agent as the baseline."""
    oc = OpenCollab(workspace, model=model)
    tools = list(
        evidence_tools(
            "file_read",
            "file_write",
            "apply_patch",
            "grep",
            "git_diff",
            "bash",
            headless=False,
        )
    )
    prompt = (
        "Fix all bugs in this repository so that it fully satisfies the specification below. "
        "Do NOT modify or weaken existing tests.\n\n"
        f"## Specification\n{task.spec}\n\n"
        f"Run `{task.check_command}` to verify your changes before finishing."
    )
    t0 = time.monotonic()
    result = await oc.agent(
        prompt,
        tools=tools,
        budget=budget,
        max_steps=max_steps,
        timeout=timeout,
        artifacts=artifacts_dir,
        trace=True,
    )
    elapsed = time.monotonic() - t0
    return {
        "status": result.status,
        "stop_reason": result.reason,
        "tokens": int(getattr(result, "tokens", 0) or 0),
        "elapsed_seconds": round(elapsed, 3),
        "repair_rounds": 0,
        "adherent": None,
        "roles_participated": ["single2"],
        "effective_model": oc.configuration.get("model"),
    }


async def run_spec_repair_mode(
    task: BenchmarkTask,
    workspace: Path,
    artifacts_dir: Path,
    *,
    budget: int,
    max_steps: int,
    timeout: float,
    model: str | None,
    max_repair_rounds: int,
) -> dict[str, Any]:
    """Run our Spec-Driven Multi-Agent Repair workflow."""
    oc = OpenCollab(workspace, model=model)
    t0 = time.monotonic()
    result = await oc.workflow(
        spec_repair,
        {
            "task": task.spec,
            "check_command": task.check_command,
            "max_repair_rounds": max_repair_rounds,
            "max_steps": max_steps,
            "allow_unisolated_shell": True,
        },
        budget=budget,
        timeout=timeout,
        artifacts=artifacts_dir,
        trace=True,
    )
    elapsed = time.monotonic() - t0
    out = result.output if isinstance(result.output, dict) else {}
    trace_file = artifacts_dir / "orchestration.jsonl"
    audit = compute_adherence_from_trace(trace_file)
    return {
        "status": result.status,
        "stop_reason": result.reason,
        "tokens": int(out.get("tokens_spent") or getattr(result, "tokens", 0) or 0),
        "elapsed_seconds": round(elapsed, 3),
        "repair_rounds": int(out.get("repair_rounds", 0)),
        "adherent": bool(out.get("adherent", audit["adherent"])),
        "roles_participated": list(out.get("roles_participated", audit["roles_seen"])),
        "effective_model": oc.configuration.get("model"),
    }


async def run_weave_mode(
    task: BenchmarkTask,
    workspace: Path,
    artifacts_dir: Path,
    *,
    budget: int,
    max_steps: int,
    timeout: float,
    model: str | None,
    max_repair_rounds: int,
) -> dict[str, Any]:
    """Run OpenCollab's built-in Weave workflow for framework-level comparison."""
    oc = OpenCollab(workspace, model=model)
    t0 = time.monotonic()
    result = await oc.workflow(
        "weave",
        {
            "groups": [
                {
                    "id": task.task_id,
                    "prompt": task.spec,
                }
            ],
            "check_commands": [task.check_command],
            "config": {
                "max_repair_rounds": max_repair_rounds,
                "max_steps": max_steps,
            },
        },
        budget=budget,
        timeout=timeout,
        artifacts=artifacts_dir,
        trace=True,
    )
    elapsed = time.monotonic() - t0
    out = result.output if isinstance(result.output, dict) else {}
    return {
        "status": result.status,
        "stop_reason": out.get("repair_stop_reason") or result.reason,
        "tokens": int(out.get("total_tokens") or getattr(result, "tokens", 0) or 0),
        "elapsed_seconds": round(elapsed, 3),
        "repair_rounds": len(out.get("repair_rounds", [])),
        "adherent": None,
        "roles_participated": ["weave-group", "weave-repair"],
        "effective_model": oc.configuration.get("model"),
    }


async def evaluate_one(
    task: BenchmarkTask,
    mode: str,
    repeat_idx: int,
    *,
    work_root: Path,
    budget: int,
    max_steps: int,
    timeout: float,
    model: str | None,
    max_repair_rounds: int,
) -> RunMetrics:
    run_dir = work_root / f"{task.task_id}__{mode}__r{repeat_idx}"
    workspace = materialize_workspace(task, run_dir / "repo")
    artifacts_dir = run_dir / "artifacts"

    try:
        if mode == "simple_oneshot":
            info = await run_simple_oneshot_baseline(
                task,
                workspace,
                artifacts_dir,
                budget=budget,
                timeout=timeout,
                model=model,
            )
        elif mode == "single":
            info = await run_single_baseline(
                task,
                workspace,
                artifacts_dir,
                budget=budget,
                max_steps=max_steps,
                timeout=timeout,
                model=model,
            )
        elif mode == "spec_repair":
            info = await run_spec_repair_mode(
                task,
                workspace,
                artifacts_dir,
                budget=budget,
                max_steps=max_steps,
                timeout=timeout,
                model=model,
                max_repair_rounds=max_repair_rounds,
            )
        elif mode == "weave":
            info = await run_weave_mode(
                task,
                workspace,
                artifacts_dir,
                budget=budget,
                max_steps=max_steps,
                timeout=timeout,
                model=model,
                max_repair_rounds=max_repair_rounds,
            )
        else:
            raise ValueError(f"Unsupported mode: {mode}")

        scores = evaluate_workspace(task, workspace)
        eff_model = str(info.get("effective_model") or model or "unknown")
        tokens = int(info["tokens"])
        return RunMetrics(
            task_id=task.task_id,
            mode=mode,
            repeat_idx=repeat_idx,
            model=eff_model,
            visible_passed=bool(scores["visible"]["ok"]),
            heldout_passed=bool(scores["heldout"]["ok"]),
            heldout_pass_count=int(scores["heldout"]["passed"]),
            heldout_total_count=int(scores["heldout"]["total"]),
            elapsed_seconds=float(info["elapsed_seconds"]),
            total_tokens=tokens,
            estimated_cost_usd=estimate_cost_usd(eff_model, tokens),
            repair_rounds=int(info["repair_rounds"]),
            adherent=info["adherent"],
            roles_participated=list(info["roles_participated"]),
            status=str(info["status"]),
            stop_reason=info["stop_reason"],
        )
    except Exception as exc:  # noqa: BLE001
        return RunMetrics(
            task_id=task.task_id,
            mode=mode,
            repeat_idx=repeat_idx,
            model=model or "unknown",
            visible_passed=False,
            heldout_passed=False,
            heldout_pass_count=0,
            heldout_total_count=0,
            elapsed_seconds=0.0,
            total_tokens=0,
            estimated_cost_usd=0.0,
            status="error",
            error=f"{type(exc).__name__}: {exc}",
        )


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run OpenCollab multi-agent repair benchmarks.")
    parser.add_argument("--benchmarks-dir", type=Path, default=REPO_ROOT / "benchmarks")
    parser.add_argument(
        "--modes",
        nargs="+",
        default=["single", "spec_repair"],
        choices=["simple_oneshot", "single", "spec_repair", "weave"],
    )
    parser.add_argument("--tasks", nargs="*", default=None, help="Optional subset of task IDs.")
    parser.add_argument("--repeats", type=int, default=1, help="Repetitions per (task, mode).")
    parser.add_argument("--budget", type=int, default=80_000, help="Token budget per run.")
    parser.add_argument("--max-steps", type=int, default=20, help="Max steps per agent session.")
    parser.add_argument("--max-repair-rounds", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=300.0, help="Timeout seconds per run.")
    parser.add_argument("--concurrency", type=int, default=3, help="Parallel task evaluations.")
    parser.add_argument("--model", type=str, default=None, help="Override configured model.")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "results" / "eval_results.json")
    args = parser.parse_args()

    tasks = load_benchmarks(args.benchmarks_dir)
    if args.tasks:
        wanted = set(args.tasks)
        tasks = [t for t in tasks if t.task_id in wanted]
    if not tasks:
        raise SystemExit("No benchmark tasks matched.")

    jobs = [
        (task, mode, rep)
        for rep in range(1, args.repeats + 1)
        for task in tasks
        for mode in args.modes
    ]
    sem = asyncio.Semaphore(max(1, args.concurrency))
    write_lock = asyncio.Lock()
    results: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="spec_repair_eval_") as tmp:
        work_root = Path(tmp)

        async def _worker(idx: int, task: BenchmarkTask, mode: str, rep: int) -> None:
            async with sem:
                print(
                    f"[START {idx}/{len(jobs)}] task={task.task_id} mode={mode} repeat={rep}/{args.repeats}",
                    flush=True,
                )
                m = await evaluate_one(
                    task,
                    mode,
                    rep,
                    work_root=work_root,
                    budget=args.budget,
                    max_steps=args.max_steps,
                    timeout=args.timeout,
                    model=args.model,
                    max_repair_rounds=args.max_repair_rounds,
                )
                async with write_lock:
                    results.append(m.to_dict())
                    results_sorted = sorted(
                        results,
                        key=lambda r: (r["task_id"], r["mode"], r["repeat_idx"]),
                    )
                    print(
                        f"[DONE {len(results)}/{len(jobs)}] {task.task_id} | {mode} (r{rep}) -> "
                        f"vis={m.visible_passed} heldout={m.heldout_passed} "
                        f"({m.heldout_pass_count}/{m.heldout_total_count}) "
                        f"tok={m.total_tokens} t={m.elapsed_seconds}s ${m.estimated_cost_usd:.4f}",
                        flush=True,
                    )
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    args.output.write_text(
                        json.dumps({"runs": results_sorted}, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )

        await asyncio.gather(
            *(_worker(i, t, md, r) for i, (t, md, r) in enumerate(jobs, 1))
        )

    print(f"\nSaved {len(results)} run records to {args.output}")


if __name__ == "__main__":
    asyncio.run(main())
