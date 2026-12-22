"""Benchmark task loader, isolated git workspace creator, and held-out evaluator."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BenchmarkTask:
    task_id: str
    title: str
    spec: str
    check_command: str
    difficulty: str
    root_dir: Path
    repo_dir: Path
    heldout_test: Path


def load_benchmarks(benchmarks_dir: Path) -> list[BenchmarkTask]:
    tasks: list[BenchmarkTask] = []
    for entry in sorted(benchmarks_dir.iterdir()):
        if not entry.is_dir():
            continue
        meta_path = entry / "task.json"
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        tasks.append(
            BenchmarkTask(
                task_id=meta["task_id"],
                title=meta["title"],
                spec=meta["spec"],
                check_command=meta.get("check_command", f"{sys.executable} -m pytest tests/ -q"),
                difficulty=meta.get("difficulty", "medium"),
                root_dir=entry,
                repo_dir=entry / "repo",
                heldout_test=entry / "heldout" / "test_heldout.py",
            )
        )
    return tasks


def materialize_workspace(task: BenchmarkTask, target_dir: Path) -> Path:
    """Copy a task's buggy repo into a fresh git-initialized workspace."""
    if target_dir.exists():
        shutil.rmtree(target_dir)
    shutil.copytree(task.repo_dir, target_dir)
    subprocess.run(["git", "init", "-q"], cwd=target_dir, check=True)
    subprocess.run(["git", "config", "user.email", "eval@opencollab.local"], cwd=target_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Eval Harness"], cwd=target_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=target_dir, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial buggy snapshot"], cwd=target_dir, check=True)
    return target_dir


def _parse_pytest_counts(output: str) -> tuple[int, int]:
    passed = 0
    failed = 0
    m_pass = re.search(r"(\d+)\s+passed", output)
    if m_pass:
        passed = int(m_pass.group(1))
    for key in ("failed", "error", "errors"):
        m_fail = re.search(rf"(\d+)\s+{key}", output)
        if m_fail:
            failed += int(m_fail.group(1))
    return passed, passed + failed


def run_pytest_suite(
    workspace: Path,
    test_target: Path | str,
    *,
    python_executable: str | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Run pytest against a workspace and return pass/fail counts + raw output."""
    py = python_executable or sys.executable
    cmd = [py, "-m", "pytest", str(test_target), "-q", "--tb=short"]
    env = {"PYTHONPATH": str(workspace), "PATH": shutil.os.environ.get("PATH", "")}
    proc = subprocess.run(
        cmd,
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    combined = proc.stdout + ("\n" + proc.stderr if proc.stderr else "")
    passed, total = _parse_pytest_counts(combined)
    return {
        "ok": proc.returncode == 0 and total > 0,
        "returncode": proc.returncode,
        "passed": passed,
        "total": total,
        "output": combined,
    }


def evaluate_workspace(
    task: BenchmarkTask,
    workspace: Path,
    *,
    python_executable: str | None = None,
) -> dict[str, Any]:
    """Evaluate both visible tests and held-out hidden tests on a workspace."""
    visible = run_pytest_suite(workspace, "tests", python_executable=python_executable)
    # Copy heldout test into a temporary file outside repo or pass its absolute path.
    heldout = run_pytest_suite(
        workspace,
        task.heldout_test.resolve(),
        python_executable=python_executable,
    )
    return {"visible": visible, "heldout": heldout}
