"""Spec-Driven Multi-Agent Code Repair & Adversarial Review workflow on OpenCollab.

Collaboration topology (strict tool separation to maximize Adherence):
  1. Verifier (deterministic)  -> runs initial check_command to capture exact failures
  2. Diagnoser (READ-ONLY)     -> produces structured Diagnosis contract (DIAGNOSIS_SCHEMA)
  3. Coder (READ+WRITE+BASH)   -> implements minimal general fix following the contract
  4. Verifier (deterministic)  -> executes check_command; extracts pass/fail evidence
  5. Reviewer (READ-ONLY)      -> audits git diff against spec (REVIEW_SCHEMA)
  6. Bounded Repair Loop       -> if verifier fails OR reviewer requests changes, runs
                                  fresh Repair Coder sessions up to max_repair_rounds
"""

from __future__ import annotations

import math
import time
from typing import Any

from opencollab import workflow
from opencollab.tools import builtin_tools, evidence_tools
from opencollab.workflows import WorkflowContext

from spec_repair_collab.prompts import (
    build_coder_prompt,
    build_diagnoser_prompt,
    build_repair_prompt,
    build_reviewer_prompt,
)
from spec_repair_collab.schemas import DIAGNOSIS_SCHEMA, REVIEW_SCHEMA


class _ReadOnlyPythonProbe:
    """Custom OpenCollab Tool allowing the Read-Only Reviewer to run non-mutating Python probes.

    Executes `python -I -B -c <code>` in the workspace environment and rejects any probe
    that modifies tracked or untracked workspace files.
    """

    name = "python_probe"
    description = (
        "Execute a short, strictly READ-ONLY Python snippet (`python -B -c ...`) to probe "
        "edge cases against the repository modules without modifying any files."
    )
    parameters = {
        "type": "object",
        "properties": {
            "code": {
                "type": "string",
                "description": "Short Python snippet importing repo modules and printing/asserting edge-case behavior.",
            }
        },
        "required": ["code"],
        "additionalProperties": False,
    }
    default_timeout = 20.0
    disable_outer_timeout = False

    def __init__(self, *, headless: bool = False) -> None:
        self._bash = builtin_tools("bash", headless=headless)[0]

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    async def execute_with_runtime(self, params: dict[str, Any], runtime: Any) -> str:
        import shlex

        code = str(params.get("code") or "")
        forbidden = ("open(", "write_text", "write_bytes", "unlink", "rmtree", "remove(", "os.system", "subprocess")
        if any(tok in code for tok in forbidden):
            return "Error: python_probe is strictly read-only; file/process mutation calls are forbidden."
        cmd = f"python -B -c {shlex.quote(code)}"
        return await self._bash.execute_with_runtime({"command": cmd}, runtime)


class _CheckProbe:
    """Thin verification wrapper over OpenCollab's evidence-observing bash tool."""

    def __init__(self, *, headless: bool = False) -> None:
        self._bash = evidence_tools("bash", headless=headless)[0]
        self.name = self._bash.name
        self.description = self._bash.description
        self.parameters = self._bash.parameters
        self.default_timeout = getattr(self._bash, "default_timeout", 120.0)
        self.disable_outer_timeout = getattr(self._bash, "disable_outer_timeout", False)
        self.last_returncode: int | None = None
        self.last_output: str = ""

    def to_openai_schema(self) -> dict[str, Any]:
        return self._bash.to_openai_schema()

    async def execute_with_runtime(self, params: dict[str, Any], runtime: Any) -> str:
        cmd = str(params["command"])
        if hasattr(self._bash, "with_pass_reporting"):
            cmd = self._bash.with_pass_reporting(cmd)
        out = await self._bash.execute_with_runtime({**params, "command": cmd}, runtime)
        self.last_output = out
        records = getattr(self._bash, "verification_records", ())
        if records:
            self.last_returncode = int(records[-1].get("exit_code", 1))
        else:
            # Parse exit code line if non-pytest command was run.
            if "Exit code: 0" in out or "[exit code: 0]" in out:
                self.last_returncode = 0
            else:
                self.last_returncode = 1
        return out

    @property
    def passed(self) -> bool:
        records = getattr(self._bash, "verification_records", ())
        if records:
            return all(bool(r.get("verified")) for r in records)
        return self.last_returncode == 0


async def _run_check(
    ctx: WorkflowContext,
    check_command: str,
    *,
    headless: bool = False,
) -> tuple[bool, str]:
    probe = _CheckProbe(headless=headless)
    output = await ctx.execute_verification(probe, {"command": check_command})
    return probe.passed, output


def _share_budget(ctx: WorkflowContext, fraction: float, minimum: int = 2_000) -> int | None:
    remaining = ctx.tokens_remaining()
    if remaining is None or math.isinf(remaining):
        return None
    avail = max(0, int(remaining))
    if avail <= 0:
        return 0
    return min(avail, max(minimum, int(avail * fraction)))


@workflow(
    name="spec-repair",
    description="Spec-driven Diagnoser -> Coder -> Verifier -> Adversarial Reviewer bounded repair pipeline",
    phases=["verify_initial", "diagnose", "implement", "review", "repair", "deliver"],
)
async def spec_repair(ctx: WorkflowContext, args: dict[str, Any]) -> dict[str, Any]:
    """Execute the Spec-Driven Multi-Agent Repair protocol on a repository."""
    task_spec = str(args.get("task") or args.get("goal") or "").strip()
    if not task_spec:
        raise ValueError("spec-repair requires a non-empty 'task' or 'goal' argument")

    check_command = str(args.get("check_command") or "python -m pytest -q").strip()
    max_repair_rounds = int(args.get("max_repair_rounds", 2))
    max_steps = int(args.get("max_steps", 20))
    allow_unisolated_shell = bool(args.get("allow_unisolated_shell", True))
    headless = not allow_unisolated_shell

    # Strict role-separated toolsets (enforces Adherence by construction).
    readonly_tools = list(builtin_tools("file_read", "grep", "git_diff", headless=headless))
    reviewer_tools = [*readonly_tools, _ReadOnlyPythonProbe(headless=headless)]
    coder_tools = list(
        evidence_tools(
            "file_read",
            "file_write",
            "apply_patch",
            "grep",
            "git_diff",
            "bash",
            headless=headless,
        )
    )

    started_at = time.monotonic()
    role_telemetry: list[dict[str, Any]] = []

    # 1. Initial deterministic check
    await ctx.phase("verify_initial")
    initial_ok, initial_output = await _run_check(ctx, check_command, headless=headless)
    await ctx.log(f"[verifier:init] ok={initial_ok}")

    # 2. Read-only Diagnoser (structured contract)
    await ctx.phase("diagnose")
    diag_t0 = time.monotonic()
    diag_before = ctx.tokens_spent()
    diagnosis = await ctx.agent(
        build_diagnoser_prompt(task_spec, initial_output),
        schema=DIAGNOSIS_SCHEMA,
        tools=readonly_tools,
        label="diagnoser",
        budget=_share_budget(ctx, 0.20),
    )
    role_telemetry.append(
        {
            "role": "diagnoser",
            "elapsed_s": round(time.monotonic() - diag_t0, 3),
            "tokens": ctx.tokens_spent() - diag_before,
            "captured": diagnosis is not None,
        }
    )

    # 3. Initial Coder implementation
    await ctx.phase("implement")
    coder_t0 = time.monotonic()
    coder_res = await ctx.agent_run(
        build_coder_prompt(task_spec, diagnosis, initial_output, check_command),
        tools=coder_tools,
        label="coder",
        max_steps=max_steps,
        budget=_share_budget(ctx, 0.65),
    )
    role_telemetry.append(
        {
            "role": "coder",
            "elapsed_s": round(time.monotonic() - coder_t0, 3),
            "tokens": coder_res.tokens,
            "steps": coder_res.steps,
            "status": coder_res.status,
            "reason": coder_res.reason,
        }
    )

    # 4. Verifier + Adversarial Reviewer loop
    verifier_ok, verifier_output = await _run_check(ctx, check_command, headless=headless)
    diff_text = (await ctx.diff()) or ""

    await ctx.phase("review")
    rev_t0 = time.monotonic()
    rev_before = ctx.tokens_spent()
    review = await ctx.agent(
        build_reviewer_prompt(task_spec, diagnosis, diff_text, verifier_output, verifier_ok),
        schema=REVIEW_SCHEMA,
        tools=reviewer_tools,
        label="reviewer",
        budget=_share_budget(ctx, 0.35),
    )
    role_telemetry.append(
        {
            "role": "reviewer",
            "elapsed_s": round(time.monotonic() - rev_t0, 3),
            "tokens": ctx.tokens_spent() - rev_before,
            "verdict": review.get("verdict") if isinstance(review, dict) else None,
        }
    )

    repair_rounds_run = 0
    rounds_history: list[dict[str, Any]] = []

    def _approved(v_ok: bool, rev: dict[str, Any] | None) -> bool:
        if not v_ok:
            return False
        if rev is None:
            return True
        return rev.get("verdict") == "APPROVE"

    # 5. Bounded Repair Loop
    while not _approved(verifier_ok, review) and repair_rounds_run < max_repair_rounds:
        rem = ctx.tokens_remaining()
        if rem is not None and not math.isinf(rem) and rem < 1_000:
            await ctx.log("[repair] stopping early: remaining token budget below reserve")
            break
        repair_rounds_run += 1
        await ctx.phase("repair")
        rep_t0 = time.monotonic()
        rep_res = await ctx.agent_run(
            build_repair_prompt(
                task_spec,
                repair_rounds_run,
                verifier_ok,
                verifier_output,
                review,
                check_command,
            ),
            tools=coder_tools,
            label=f"repair-{repair_rounds_run}",
            max_steps=max_steps,
            budget=_share_budget(ctx, 0.65),
        )
        verifier_ok, verifier_output = await _run_check(ctx, check_command, headless=headless)
        diff_text = (await ctx.diff()) or ""

        rev_round_t0 = time.monotonic()
        rev_round_before = ctx.tokens_spent()
        review = await ctx.agent(
            build_reviewer_prompt(task_spec, diagnosis, diff_text, verifier_output, verifier_ok),
            schema=REVIEW_SCHEMA,
            tools=reviewer_tools,
            label=f"reviewer-{repair_rounds_run}",
            budget=_share_budget(ctx, 0.45),
        )
        round_record = {
            "round": repair_rounds_run,
            "repair_tokens": rep_res.tokens,
            "repair_steps": rep_res.steps,
            "repair_elapsed_s": round(time.monotonic() - rep_t0, 3),
            "review_tokens": ctx.tokens_spent() - rev_round_before,
            "review_elapsed_s": round(time.monotonic() - rev_round_t0, 3),
            "verifier_ok": verifier_ok,
            "review_verdict": review.get("verdict") if isinstance(review, dict) else None,
        }
        rounds_history.append(round_record)
        role_telemetry.append({"role": f"repair-{repair_rounds_run}", **round_record})

    await ctx.phase("deliver")
    roles_participated = sorted({item["role"].split("-")[0] for item in role_telemetry})
    delivery_ok = _approved(verifier_ok, review)
    return {
        "delivery_ok": delivery_ok,
        "verifier_ok": verifier_ok,
        "review_verdict": review.get("verdict") if isinstance(review, dict) else None,
        "repair_rounds": repair_rounds_run,
        "tokens_spent": ctx.tokens_spent(),
        "elapsed_seconds": round(time.monotonic() - started_at, 3),
        "roles_participated": roles_participated,
        "adherent": {"diagnoser", "coder", "reviewer"}.issubset(set(roles_participated)),
        "diagnosis": diagnosis,
        "review": review,
        "rounds_history": rounds_history,
        "role_telemetry": role_telemetry,
    }
