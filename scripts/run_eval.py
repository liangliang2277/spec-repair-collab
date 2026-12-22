"""Unified experiment runner comparing Single2 baseline vs Spec-Repair vs Weave on OpenCollab.

Supports single-factor ablation flags (`--spec-preset v1|v2`, `--coder-share`,
`--direct-doc-read` / `--no-direct-doc-read`, `--enable-probe` / `--no-enable-probe`)
and sanitized trace/patch archiving (`--save-artifacts-dir`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from opencollab import OpenCollab
from opencollab.tools import evidence_tools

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


def _sanitize_text(text: str) -> str:
    """Redact temporary/host paths and potential bearer keys before archiving traces."""
    text = re.sub(r"sk-[A-Za-z0-9]{16,}", "sk-REDACTED", text)
    text = re.sub(r"/tmp/spec_repair_eval_[^/\"'\s]+", "/tmp/SPEC_EVAL_RUN", text)
    text = re.sub(r"/mnt/[a-zA-Z]/[^\s\"']+", "<HOST_REPO_PATH>", text)
    return text


def _archive_run_evidence(
    archive_dir: Path,
    *,
    workspace: Path,
    artifacts_dir: Path,
    workflow_output: dict[str, Any] | None,
    eval_scores: dict[str, Any],
) -> None:
    """Persist sanitized orchestration.jsonl, session summaries, git diff, and workflow telemetry."""
    archive_dir.mkdir(parents=True, exist_ok=True)
    # 1. Git patch produced in workspace
    diff_proc = subprocess.run(
        ["git", "diff"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    (archive_dir / "final.patch").write_text(_sanitize_text(diff_proc.stdout), encoding="utf-8")

    # 2. Workflow output & role telemetry (includes coder hard_budget_tokens, stop reason, SHA-256 checks)
    if workflow_output is not None:
        (archive_dir / "workflow_output.json").write_text(
            _sanitize_text(json.dumps(workflow_output, indent=2, ensure_ascii=False)),
            encoding="utf-8",
        )

    # 3. OpenCollab orchestration / trajectory JSONL files
    if artifacts_dir.exists():
        for jsonl_file in sorted(artifacts_dir.rglob("*.jsonl")):
            rel_name = "__".join(jsonl_file.relative_to(artifacts_dir).parts)
            raw = jsonl_file.read_text(encoding="utf-8", errors="replace")
            (archive_dir / rel_name).write_text(_sanitize_text(raw), encoding="utf-8")
        manifest = artifacts_dir / "workflow_manifest.json"
        if manifest.exists():
            (archive_dir / "workflow_manifest.json").write_text(
                _sanitize_text(manifest.read_text(encoding="utf-8", errors="replace")),
                encoding="utf-8",
            )

    # 4. Pytest evaluation summary
    (archive_dir / "pytest_scores.json").write_text(
        _sanitize_text(json.dumps(eval_scores, indent=2, ensure_ascii=False)),
        encoding="utf-8",
    )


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
        "workflow_output": None,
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
        "workflow_output": None,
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
    spec_workflow_overrides: dict[str, Any],
) -> dict[str, Any]:
    """Run our Spec-Driven Multi-Agent Repair workflow."""
    oc = OpenCollab(workspace, model=model)
    wf_args: dict[str, Any] = {
        "task": task.spec,
        "check_command": task.check_command,
        "max_repair_rounds": max_repair_rounds,
        "max_steps": max_steps,
        "allow_unisolated_shell": True,
        **spec_workflow_overrides,
    }
    t0 = time.monotonic()
    result = await oc.workflow(
        spec_repair,
        wf_args,
        budget=budget,
        timeout=timeout,
        artifacts=artifacts_dir,
        trace=True,
    )
    elapsed = time.monotonic() - t0
    out = result.output if isinstance(result.output, dict) else {}
    trace_file = artifacts_dir / "orchestration.jsonl"
    audit = compute_adherence_from_trace(trace_file)
    readonly_ok = bool(out.get("readonly_integrity_ok", True))
    trace_ok = (not audit["trace_found"]) or (audit["readonly_violations"] == 0 and audit["refusals"] == 0)
    return {
        "status": result.status,
        "stop_reason": result.reason,
        "tokens": int(out.get("tokens_spent") or getattr(result, "tokens", 0) or 0),
        "elapsed_seconds": round(elapsed, 3),
        "repair_rounds": int(out.get("repair_rounds", 0)),
        "adherent": bool(out.get("adherent", False)) and readonly_ok and trace_ok,
        "roles_participated": list(out.get("roles_participated", audit["roles_seen"])),
        "effective_model": oc.configuration.get("model"),
        "workflow_output": out,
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
        "workflow_output": out,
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
    spec_workflow_overrides: dict[str, Any],
    save_artifacts_root: Path | None,
    mode_label_override: str | None = None,
) -> RunMetrics:
    effective_mode_label = mode_label_override or mode
    run_tag = f"{task.task_id}__{effective_mode_label}__r{repeat_idx}"
    run_dir = work_root / run_tag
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
                spec_workflow_overrides=spec_workflow_overrides,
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
        if save_artifacts_root is not None:
            _archive_run_evidence(
                save_artifacts_root / run_tag,
                workspace=workspace,
                artifacts_dir=artifacts_dir,
                workflow_output=info.get("workflow_output"),
                eval_scores={
                    "visible": {k: v for k, v in scores["visible"].items() if k != "output"},
                    "heldout": {k: v for k, v in scores["heldout"].items() if k != "output"},
                },
            )
        eff_model = str(info.get("effective_model") or model or "unknown")
        tokens = int(info["tokens"])
        return RunMetrics(
            task_id=task.task_id,
            mode=effective_mode_label,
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
            mode=effective_mode_label,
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
    parser.add_argument("--budget", type=int, default=220_000, help="Token budget per run.")
    parser.add_argument("--max-steps", type=int, default=20, help="Max steps per agent session.")
    parser.add_argument("--max-repair-rounds", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=300.0, help="Timeout seconds per run.")
    parser.add_argument("--concurrency", type=int, default=3, help="Parallel task evaluations.")
    parser.add_argument("--model", type=str, default=None, help="Override configured model.")
    parser.add_argument("--spec-preset", choices=["v1", "v2"], default="v2")
    parser.add_argument("--coder-share", type=float, default=None)
    parser.add_argument("--direct-doc-read", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--enable-probe", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--mode-label", type=str, default=None, help="Custom label in output JSON.")
    parser.add_argument(
        "--save-artifacts-dir",
        type=Path,
        default=None,
        help="Optional directory to persist sanitized traces, workflow telemetry, and patches.",
    )
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "results" / "eval_results.json")
    args = parser.parse_args()

    spec_overrides: dict[str, Any] = {"preset": args.spec_preset}
    if args.coder_share is not None:
        spec_overrides["coder_budget_share"] = args.coder_share
    if args.direct_doc_read is not None:
        spec_overrides["direct_doc_read"] = args.direct_doc_read
    if args.enable_probe is not None:
        spec_overrides["enable_probe"] = args.enable_probe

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
                label = args.mode_label if (args.mode_label and len(args.modes) == 1) else mode
                print(
                    f"[START {idx}/{len(jobs)}] task={task.task_id} mode={label} repeat={rep}/{args.repeats}",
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
                    spec_workflow_overrides=spec_overrides,
                    save_artifacts_root=args.save_artifacts_dir,
                    mode_label_override=label,
                )
                async with write_lock:
                    results.append(m.to_dict())
                    results_sorted = sorted(
                        results,
                        key=lambda r: (r["task_id"], r["mode"], r["repeat_idx"]),
                    )
                    print(
                        f"[DONE {len(results)}/{len(jobs)}] {task.task_id} | {label} (r{rep}) -> "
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
