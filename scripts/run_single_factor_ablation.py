"""Historical staged configuration comparison from spec_repair v1 to v2.

Runs 4 arms on Tasks 10 & 11 (3 repeats each = 24 attempts). Some transitions
change multiple settings; this is not a single-factor causal ablation.
  A0_v1_repro          : budget=140k, coder_share=0.55, direct_doc_read=False, enable_probe=False
  A1_budget_only       : budget=220k, coder_share=0.65, direct_doc_read=False, enable_probe=False
  A2_budget_plus_doc   : budget=220k, coder_share=0.65, direct_doc_read=True,  enable_probe=False
  A3_v2_with_probe     : budget=220k, coder_share=0.65, direct_doc_read=True,  enable_probe=True

A0 -> A1 changes both total budget and coder share. A2 -> A3 also changes
diagnoser and reviewer shares through the v2 preset. Arm names are retained to
match the archived JSON; do not interpret them as isolated treatment effects.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from run_eval import evaluate_one  # noqa: E402
from spec_repair_collab.benchmarks import load_benchmarks  # noqa: E402

ARMS: list[tuple[str, int, dict[str, Any]]] = [
    (
        "A0_v1_repro",
        140_000,
        {
            "preset": "v1",
            "coder_budget_share": 0.55,
            "direct_doc_read": False,
            "enable_probe": False,
        },
    ),
    (
        "A1_budget_only",
        220_000,
        {
            "preset": "v1",
            "coder_budget_share": 0.65,
            "direct_doc_read": False,
            "enable_probe": False,
        },
    ),
    (
        "A2_budget_plus_doc",
        220_000,
        {
            "preset": "v1",
            "coder_budget_share": 0.65,
            "direct_doc_read": True,
            "enable_probe": False,
        },
    ),
    (
        "A3_v2_with_probe",
        220_000,
        {
            "preset": "v2",
            "coder_budget_share": 0.65,
            "direct_doc_read": True,
            "enable_probe": True,
        },
    ),
]


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument(
        "--tasks",
        nargs="+",
        default=["10_symptom_order_book", "11_symptom_config_loader"],
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "results" / "ablation_single_factor_v1_to_v2.json",
    )
    parser.add_argument(
        "--traces-dir",
        type=Path,
        default=REPO_ROOT / "results" / "traces" / "ablation_v1_to_v2",
    )
    args = parser.parse_args()

    for path in (args.output, args.traces_dir):
        if path.exists():
            parser.error(f"{path} already exists; choose fresh --output and --traces-dir paths to preserve prior evidence")

    all_tasks = {t.task_id: t for t in load_benchmarks(REPO_ROOT / "benchmarks")}
    tasks = [all_tasks[tid] for tid in args.tasks]

    jobs = [
        (arm_name, budget, overrides, task, rep)
        for rep in range(1, args.repeats + 1)
        for task in tasks
        for arm_name, budget, overrides in ARMS
    ]

    sem = asyncio.Semaphore(max(1, args.concurrency))
    lock = asyncio.Lock()
    records: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="oc_ablation_") as tmp:
        work_root = Path(tmp)

        async def _run_job(idx: int, arm_name: str, budget: int, overrides: dict[str, Any], task, rep: int) -> None:
            async with sem:
                print(f"[ABLATION {idx}/{len(jobs)}] {arm_name} | {task.task_id} (r{rep})", flush=True)
                # Archive repeat 1 of every (task, arm) + any failed run so representative traces & failure evidence stay in repo!
                m = await evaluate_one(
                    task,
                    "spec_repair",
                    rep,
                    work_root=work_root,
                    budget=budget,
                    max_steps=20,
                    timeout=300.0,
                    model=None,
                    max_repair_rounds=2,
                    spec_workflow_overrides=overrides,
                    save_artifacts_root=args.traces_dir,
                    mode_label_override=arm_name,
                )
                async with lock:
                    records.append(m.to_dict())
                    records_sorted = sorted(records, key=lambda r: (r["mode"], r["task_id"], r["repeat_idx"]))
                    print(
                        f"[DONE {len(records)}/{len(jobs)}] {arm_name} | {task.task_id} (r{rep}) -> "
                        f"vis={m.visible_passed} heldout={m.heldout_passed} "
                        f"({m.heldout_pass_count}/{m.heldout_total_count}) "
                        f"tok={m.total_tokens} t={m.elapsed_seconds}s adh={m.adherent}",
                        flush=True,
                    )
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    args.output.write_text(
                        json.dumps({"runs": records_sorted}, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )

        await asyncio.gather(
            *(_run_job(i, an, bg, ov, tk, rp) for i, (an, bg, ov, tk, rp) in enumerate(jobs, 1))
        )

    print("\n=== Single-Factor Ablation Summary ===")
    for arm_name, budget, _ in ARMS:
        rows = [r for r in records if r["mode"] == arm_name]
        n = len(rows)
        vis = sum(1 for r in rows if r["visible_passed"])
        held = sum(1 for r in rows if r["heldout_passed"])
        adh = sum(1 for r in rows if r.get("adherent") is True)
        tok = statistics.mean(r["total_tokens"] for r in rows) if rows else 0
        lat = statistics.mean(r["elapsed_seconds"] for r in rows) if rows else 0
        print(
            f"{arm_name:22s} (budget={budget}) | vis={vis}/{n} ({100*vis/n:.1f}%) | "
            f"heldout={held}/{n} ({100*held/n:.1f}%) | adh={adh}/{n} | tok={tok:.0f} | lat={lat:.2f}s"
        )


if __name__ == "__main__":
    asyncio.run(main())
