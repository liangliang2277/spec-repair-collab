"""Aggregate evaluation JSON runs into Markdown comparison tables."""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


def _mean_std(values: list[float]) -> str:
    if not values:
        return "-"
    if len(values) == 1:
        return f"{values[0]:.2f}"
    return f"{statistics.mean(values):.2f} ± {statistics.stdev(values):.2f}"


def summarize(runs: list[dict[str, Any]]) -> str:
    by_mode: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in runs:
        by_mode[row["mode"]].append(row)

    lines = [
        "## Experiment Summary (Overall)",
        "",
        "| Mode | Runs | Visible Pass | Held-out Pass | Avg Latency (s) | Avg Tokens | Est. Cost (USD) | Role Participation* |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for mode, rows in sorted(by_mode.items()):
        n = len(rows)
        vis = sum(1 for r in rows if r["visible_passed"])
        held = sum(1 for r in rows if r["heldout_passed"])
        lat = _mean_std([float(r["elapsed_seconds"]) for r in rows])
        tok = _mean_std([float(r["total_tokens"]) for r in rows])
        cost = sum(float(r["estimated_cost_usd"]) for r in rows) / n
        adh_rows = [r["adherent"] for r in rows if r.get("adherent") is not None]
        adh_str = f"{sum(adh_rows)}/{len(adh_rows)} ({100*sum(adh_rows)/len(adh_rows):.1f}%)" if adh_rows else "N/A"
        lines.append(
            f"| `{mode}` | {n} | {vis}/{n} ({100*vis/n:.1f}%) | {held}/{n} ({100*held/n:.1f}%) "
            f"| {lat} | {tok} | ${cost:.5f} | {adh_str} |"
        )

    lines.extend([
        "",
        "* `adherent` in the historical JSON records whether the workflow reported all required roles. It does not establish OpenCollab Adherence or read-only isolation. Costs use an assumed 75/25 input/output token split and fixed local prices.",
    ])

    # Per-task breakdown
    by_task_mode: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in runs:
        by_task_mode[(row["task_id"], row["mode"])].append(row)

    lines.extend(
        [
            "",
            "## Per-Task Breakdown",
            "",
            "| Task | Mode | Held-out Pass | Mean Latency (s) | Mean Tokens | Mean Repair Rounds |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for (task_id, mode), rows in sorted(by_task_mode.items()):
        n = len(rows)
        held = sum(1 for r in rows if r["heldout_passed"])
        lat = _mean_std([float(r["elapsed_seconds"]) for r in rows])
        tok = _mean_std([float(r["total_tokens"]) for r in rows])
        rep = statistics.mean(float(r.get("repair_rounds", 0)) for r in rows)
        lines.append(f"| `{task_id}` | `{mode}` | {held}/{n} | {lat} | {tok} | {rep:.2f} |")

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Markdown tables from eval_results.json")
    parser.add_argument("input_json", type=Path)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    payload = json.loads(args.input_json.read_text(encoding="utf-8"))
    md = summarize(payload.get("runs", []))
    if args.out:
        args.out.write_text(md, encoding="utf-8")
        print(f"Wrote summary to {args.out}")
    else:
        print(md)


if __name__ == "__main__":
    main()
