"""Sanity-check that all 6 benchmark tasks load cleanly and fail in their initial buggy state."""

from __future__ import annotations

from pathlib import Path

import pytest

from spec_repair_collab.benchmarks import evaluate_workspace, load_benchmarks, materialize_workspace

BENCHMARKS_DIR = Path(__file__).resolve().parent.parent / "benchmarks"


def test_at_least_five_benchmarks_exist():
    tasks = load_benchmarks(BENCHMARKS_DIR)
    assert len(tasks) >= 6


@pytest.mark.parametrize(
    "task",
    load_benchmarks(BENCHMARKS_DIR),
    ids=lambda t: t.task_id,
)
def test_initial_buggy_repo_fails_visible_and_heldout(tmp_path, task):
    ws = materialize_workspace(task, tmp_path / task.task_id)
    scores = evaluate_workspace(task, ws)
    assert scores["visible"]["total"] >= 1
    assert scores["heldout"]["total"] >= 2
    assert scores["visible"]["ok"] is False, f"{task.task_id} visible suite unexpectedly passed!"
    assert scores["heldout"]["ok"] is False, f"{task.task_id} held-out suite unexpectedly passed!"
