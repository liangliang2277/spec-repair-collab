"""Merge clean multi-mode evaluation batches and produce publication-ready Markdown summaries."""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = REPO_ROOT / "results"


def _load_runs(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["runs"] if isinstance(data, dict) else data


def main() -> None:
    # 1. Assemble canonical 13-task x 3-mode (simple_oneshot, single, spec_repair v2) x 3-repeat = 117 runs
    by_key: dict[tuple[str, str, int], dict[str, Any]] = {}

    # Tasks 01..08 (single & spec_repair)
    for row in _load_runs(RESULTS_DIR / "eval_deepseek_3repeats.json"):
        by_key[(row["task_id"], row["mode"], row["repeat_idx"])] = row

    # Task 09 (single & spec_repair)
    for row in _load_runs(RESULTS_DIR / "eval_deepseek_symptom_3repeats.json"):
        if row["task_id"] == "09_symptom_auth_session":
            by_key[(row["task_id"], row["mode"], row["repeat_idx"])] = row

    # Tasks 10..13 (single & spec_repair v2)
    for row in _load_runs(RESULTS_DIR / "eval_deepseek_v2_hard_3repeats.json"):
        by_key[(row["task_id"], row["mode"], row["repeat_idx"])] = row

    # Tasks 01..13 (simple_oneshot)
    for row in _load_runs(RESULTS_DIR / "eval_deepseek_oneshot_3repeats.json"):
        by_key[(row["task_id"], row["mode"], row["repeat_idx"])] = row

    retry_file = RESULTS_DIR / "eval_oneshot_01_r1_retry.json"
    if retry_file.exists():
        for row in _load_runs(retry_file):
            if row.get("status") != "error":
                by_key[(row["task_id"], row["mode"], row["repeat_idx"])] = row

    merged = [by_key[k] for k in sorted(by_key)]
    (RESULTS_DIR / "eval_results.json").write_text(
        json.dumps({"runs": merged}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"Total merged canonical runs: {len(merged)}")
    for mode in ("simple_oneshot", "single", "spec_repair"):
        rows = [r for r in merged if r["mode"] == mode]
        n = len(rows)
        vis = sum(1 for r in rows if r["visible_passed"])
        held = sum(1 for r in rows if r["heldout_passed"])
        lats = [float(r["elapsed_seconds"]) for r in rows]
        toks = [float(r["total_tokens"]) for r in rows]
        costs = [float(r["estimated_cost_usd"]) for r in rows]
        adh = [r["adherent"] for r in rows if r.get("adherent") is not None]
        adh_s = f"{sum(adh)}/{len(adh)} ({100*sum(adh)/len(adh):.1f}%)" if adh else "N/A"
        print(
            f"{mode:16s} | n={n:2d} | vis={vis}/{n} ({100*vis/n:.1f}%) | "
            f"heldout={held}/{n} ({100*held/n:.1f}%) | "
            f"lat={statistics.mean(lats):.2f}±{statistics.stdev(lats):.2f}s | "
            f"tok={statistics.mean(toks):.0f}±{statistics.stdev(toks):.0f} | "
            f"avg_cost=${statistics.mean(costs):.4f} (total=${sum(costs):.4f}) | adh={adh_s}"
        )

    # 2. Ablation: spec_repair v1 vs v2 on Tasks 10 & 11
    v1_rows = [
        r
        for r in _load_runs(RESULTS_DIR / "eval_deepseek_symptom_3repeats.json")
        if r["mode"] == "spec_repair" and r["task_id"] in {"10_symptom_order_book", "11_symptom_config_loader"}
    ]
    v2_rows = [
        r
        for r in _load_runs(RESULTS_DIR / "eval_deepseek_v2_hard_3repeats.json")
        if r["mode"] == "spec_repair" and r["task_id"] in {"10_symptom_order_book", "11_symptom_config_loader"}
    ]
    print("\n--- Ablation on Multi-File Symptom Tasks (10 & 11, 6 runs each) ---")
    for label, rows in (("spec_repair_v1 (static review + 0.55 cap)", v1_rows), ("spec_repair_v2 (python_probe + 0.65 cap)", v2_rows)):
        n = len(rows)
        vis = sum(1 for r in rows if r["visible_passed"])
        held = sum(1 for r in rows if r["heldout_passed"])
        print(
            f"{label:42s} | vis={vis}/{n} ({100*vis/n:.1f}%) | heldout={held}/{n} ({100*held/n:.1f}%) | "
            f"lat={statistics.mean(r['elapsed_seconds'] for r in rows):.2f}s | "
            f"tok={statistics.mean(r['total_tokens'] for r in rows):.0f}"
        )

    # 3. Live Weave Before vs After
    weave_rows = json.loads((RESULTS_DIR / "weave_live_deepseek_ablation.json").read_text(encoding="utf-8"))
    print("\n--- Live DeepSeek Weave Fix Before vs After (3 repeats each) ---")
    for variant in ("before_v096", "after_fix"):
        rows = [r for r in weave_rows if r["variant"] == variant]
        n = len(rows)
        ok = sum(1 for r in rows if r["delivery_ok"])
        print(
            f"{variant:14s} | delivery_ok={ok}/{n} ({100*ok/n:.1f}%) | "
            f"rounds={statistics.mean(r['repair_rounds_executed'] for r in rows):.1f} | "
            f"lat={statistics.mean(r['elapsed_seconds'] for r in rows):.2f}±{statistics.stdev(r['elapsed_seconds'] for r in rows):.2f}s | "
            f"tok={statistics.mean(r['total_tokens'] for r in rows):.0f}±{statistics.stdev(r['total_tokens'] for r in rows):.0f}"
        )


if __name__ == "__main__":
    main()
