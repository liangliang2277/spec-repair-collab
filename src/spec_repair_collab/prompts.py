"""Role-specific prompts for the Spec-Driven Multi-Agent Repair workflow."""

from __future__ import annotations

import json
from typing import Any


def build_diagnoser_prompt(
    task_spec: str,
    initial_check_output: str,
) -> str:
    return (
        "You are the READ-ONLY Diagnoser & Spec Analyst in a multi-agent code repair team.\n"
        "You CANNOT edit files. Your job is to inspect the repository, read the failing test "
        "evidence, and produce an accurate root-cause diagnosis and repair contract.\n\n"
        "## Task Specification\n"
        f"{task_spec}\n\n"
        "## Initial Failing Verification Output\n"
        f"```\n{initial_check_output[:4000]}\n```\n\n"
        "## Instructions\n"
        "1. Read the relevant source and test files using `file_read` / `grep`.\n"
        "2. Identify EVERY distinct root cause (do not stop at the first bug).\n"
        "3. List every boundary condition and hidden invariant implied by the specification.\n"
        "4. Submit your structured diagnosis using `structured_output`.\n"
    )


def build_coder_prompt(
    task_spec: str,
    diagnosis: dict[str, Any] | None,
    initial_check_output: str,
    check_command: str,
    *,
    direct_doc_read: bool = True,
) -> str:
    diag_block = (
        json.dumps(diagnosis, indent=2, ensure_ascii=False)
        if diagnosis is not None
        else "(No structured diagnosis available; inspect repository directly.)"
    )
    if direct_doc_read:
        instructions = (
            "## Instructions\n"
            "1. Read ALL relevant source files and any repository docs (`SPEC.md`, `DESIGN.md`, "
            "`ARCHITECTURE.md`, docstrings) directly before editing so no detail is lost.\n"
            "2. Apply clean code changes to the source files (do NOT modify or delete existing test assertions).\n"
            f"3. Run `{check_command}` via `bash` to confirm all visible checks pass.\n"
            "4. Double-check every edge case listed in the Diagnoser contract and source documentation.\n"
            "5. Summarize the changes you made and the verification result.\n"
        )
    else:
        # Preserved v1 Coder instructions for controlled ablation reproduction.
        instructions = (
            "## Instructions\n"
            "1. Apply clean code changes to the source files (do NOT modify or delete test assertions).\n"
            f"2. Run `{check_command}` via `bash` to confirm all visible checks pass.\n"
            "3. Double-check every edge case listed in the Diagnoser contract.\n"
            "4. Summarize the changes you made and the verification result.\n"
        )
    return (
        "You are the Coder in a multi-agent code repair team.\n"
        "Implement a clean, minimal, general fix that satisfies the full specification "
        "(never hardcode test inputs or weaken existing tests).\n\n"
        "## Task Specification\n"
        f"{task_spec}\n\n"
        "## Diagnoser's Root-Cause & Edge-Case Contract\n"
        f"```json\n{diag_block}\n```\n\n"
        "## Initial Failing Verification Output\n"
        f"```\n{initial_check_output[:3000]}\n```\n\n"
        f"{instructions}"
    )


def build_reviewer_prompt(
    task_spec: str,
    diagnosis: dict[str, Any] | None,
    diff_text: str,
    verifier_output: str,
    verifier_ok: bool,
    *,
    enable_probe: bool = True,
) -> str:
    diag_block = (
        json.dumps(diagnosis, indent=2, ensure_ascii=False)
        if diagnosis is not None
        else "{}"
    )
    if enable_probe:
        instructions = (
            "## Instructions\n"
            "1. Read modified source files and any repository docs (`SPEC.md`, `DESIGN.md`, `ARCHITECTURE.md`) with `file_read`.\n"
            "2. Actively use `python_probe` to test adversarial boundary inputs, security bypasses, type/rounding edge cases, and state-mutation invariants that visible tests might omit!\n"
            "3. Return `APPROVE` ONLY if `verifier_ok` is True AND your adversarial probes pass with zero concrete blocking issues. "
            "Otherwise return `REQUEST_CHANGES` with exact failing probe counterexamples in `blocking_issues`.\n"
            "4. Submit your verdict via `structured_output`.\n"
        )
    else:
        # Preserved v1 static-only Reviewer instructions for controlled ablation reproduction.
        instructions = (
            "## Instructions\n"
            "1. Read the modified source files with `file_read` if you need surrounding context.\n"
            "2. Check for: off-by-one errors, empty/null/boundary inputs, state mutation bugs, "
            "hardcoded shortcuts, or violated invariants from the specification.\n"
            "3. Return `APPROVE` ONLY if `verifier_ok` is True AND no concrete blocking issues remain. "
            "Otherwise return `REQUEST_CHANGES` with actionable `blocking_issues`.\n"
            "4. Submit your verdict via `structured_output`.\n"
        )
    return (
        "You are the READ-ONLY Adversarial Reviewer in a multi-agent code repair team.\n"
        "You CANNOT edit files. Your job is to rigorously audit the Coder's patch against the "
        "specification and try to find edge cases, subtle regressions, or spec violations that "
        "visible tests might not cover.\n\n"
        "## Task Specification\n"
        f"{task_spec}\n\n"
        "## Original Diagnosis & Edge Cases\n"
        f"```json\n{diag_block}\n```\n\n"
        "## Current Verifier Status\n"
        f"verifier_ok={verifier_ok}\n"
        f"```\n{verifier_output[:3000]}\n```\n\n"
        "## Current Git Diff\n"
        f"```diff\n{diff_text[:6000]}\n```\n\n"
        f"{instructions}"
    )


def build_repair_prompt(
    task_spec: str,
    round_num: int,
    verifier_ok: bool,
    verifier_output: str,
    review: dict[str, Any] | None,
    check_command: str,
) -> str:
    review_block = (
        json.dumps(review, indent=2, ensure_ascii=False)
        if review is not None
        else "(No review feedback)"
    )
    return (
        f"You are the Repair Coder (Round {round_num}) in a multi-agent code repair team.\n"
        "Fix all remaining test failures and blocking review issues cleanly.\n\n"
        "## Task Specification\n"
        f"{task_spec}\n\n"
        "## Executable Verifier Result\n"
        f"verifier_ok={verifier_ok}\n"
        f"```\n{verifier_output[:3500]}\n```\n\n"
        "## Adversarial Reviewer Feedback\n"
        f"```json\n{review_block}\n```\n\n"
        "## Instructions\n"
        "1. Address every failing test and every blocking issue raised by the Reviewer.\n"
        f"2. Run `{check_command}` via `bash` to confirm all tests pass.\n"
        "3. Keep changes minimal, general, and free of regressions.\n"
    )
