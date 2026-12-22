"""Spec-Driven Multi-Agent Code Repair & Adversarial Review workflow on OpenCollab.

Collaboration topology:
  1. Verifier (deterministic)  -> runs initial check_command to capture exact failures
  2. Diagnoser (READ-ONLY)     -> produces structured Diagnosis contract (DIAGNOSIS_SCHEMA)
  3. Coder (READ+WRITE+BASH)   -> implements minimal general fix following the contract
  4. Verifier (deterministic)  -> executes check_command; extracts pass/fail evidence
  5. Reviewer (READ-ONLY)      -> audits git diff + runs probes in disposable read-only copy
  6. Bounded Repair Loop       -> if verifier fails OR reviewer requests changes, runs
                                  fresh Repair Coder sessions up to max_repair_rounds

Workspace immutability during Diagnoser and Reviewer phases is audited via SHA-256 tree digests,
and `python_probe` runs inside a temporary `chmod 0444/0555` snapshot outside the live workspace.
"""

from __future__ import annotations

import base64
import hashlib
import math
import os
import shlex
import time
from pathlib import Path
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

_IGNORE_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def snapshot_workspace_sha256(workspace_root: str | Path | None) -> str | None:
    """Compute a deterministic SHA-256 tree digest over all non-ignored files in workspace."""
    if not workspace_root:
        return None
    root = Path(workspace_root)
    if not root.is_dir():
        return None
    hasher = hashlib.sha256()
    entries: list[tuple[str, bytes]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _IGNORE_DIRS)
        for fname in sorted(filenames):
            if fname.endswith((".pyc", ".pyo")):
                continue
            fpath = Path(dirpath) / fname
            rel = fpath.relative_to(root).as_posix()
            try:
                data = fpath.read_bytes()
            except OSError:
                continue
            entries.append((rel, data))
    for rel, data in sorted(entries, key=lambda x: x[0]):
        file_digest = hashlib.sha256(data).hexdigest()
        hasher.update(f"{rel}\0{len(data)}\0{file_digest}\n".encode("utf-8"))
    return hasher.hexdigest()


_EPHEMERAL_PROBE_CHILD = """\
import base64, os, sys

sys.path.insert(0, os.getcwd())
code = base64.b64decode(sys.argv[1]).decode("utf-8")
_WRITE_FLAGS = (
    os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
)
_BLOCKED_EVENTS = {
    "os.remove", "os.unlink", "os.rmdir", "os.mkdir", "os.renames",
    "os.rename", "os.replace", "os.chmod", "os.chown", "os.link", "os.symlink",
    "os.truncate", "os.system", "os.exec", "os.spawn", "os.posix_spawn",
    "os.fork", "subprocess.Popen", "shutil.rmtree", "shutil.move",
    "shutil.copyfile", "ctypes.dlopen", "ctypes.dlsym", "sqlite3.connect",
}

def _readonly_audit_hook(event, args):
    if event == "open":
        mode = args[1] if len(args) > 1 else "r"
        flags = args[2] if len(args) > 2 else 0
        if isinstance(mode, str) and any(c in mode for c in ("w", "a", "x", "+")):
            raise PermissionError(f"python_probe blocked write open: {args[0]!r}")
        if isinstance(flags, int) and (flags & _WRITE_FLAGS):
            raise PermissionError(f"python_probe blocked write flags on: {args[0]!r}")
    elif event in _BLOCKED_EVENTS:
        raise PermissionError(f"python_probe blocked mutating event: {event}")

sys.addaudithook(_readonly_audit_hook)
ns = {"__name__": "__main__"}
exec(compile(code, "<python_probe>", "exec"), ns, ns)
"""

_EPHEMERAL_PROBE_RUNNER = """\
import base64, os, shutil, stat, subprocess, sys, tempfile

src = os.getcwd()
encoded_user_code = sys.argv[1]
child_driver = base64.b64decode(sys.argv[2]).decode("utf-8")
tmp_parent = tempfile.mkdtemp(prefix="oc_ro_probe_")
snap = os.path.join(tmp_parent, "workspace")

def _ignore(_dir, names):
    return [n for n in names if n in {".git", "__pycache__", ".pytest_cache"} or n.endswith(".pyc")]

try:
    shutil.copytree(src, snap, ignore=_ignore)
    for dirpath, dirnames, filenames in os.walk(snap, topdown=False):
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if not os.path.islink(p):
                os.chmod(p, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        os.chmod(dirpath, stat.S_IRUSR | stat.S_IXUSR | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": snap,
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": tmp_parent,
    }
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-c", child_driver, encoded_user_code],
        cwd=snap,
        env=env,
        capture_output=True,
        text=True,
        timeout=12,
    )
    if proc.stdout:
        sys.stdout.write(proc.stdout[:4000])
    if proc.stderr:
        sys.stderr.write(proc.stderr[:4000])
    sys.exit(proc.returncode)
finally:
    for dirpath, dirnames, filenames in os.walk(tmp_parent, topdown=False):
        try:
            os.chmod(dirpath, stat.S_IRWXU)
        except OSError:
            pass
        for fn in filenames:
            try:
                os.chmod(os.path.join(dirpath, fn), stat.S_IRWXU)
            except OSError:
                pass
    shutil.rmtree(tmp_parent, ignore_errors=True)
"""


class _ReadOnlyPythonProbe:
    """Execute reviewer Python probes inside an ephemeral read-only workspace copy.

    Copies the workspace into a disposable `/tmp/oc_ro_probe_*` directory, strips all write
    permission bits (`0444` files / `0555` directories), runs `python -I -B -c <code>` with
    `cwd` set to the disposable copy, and deletes the temporary tree afterwards. This prevents
    probe code from modifying the live delivery workspace via relative paths or normal file writes,
    though it is still local OS process isolation rather than a container/VM boundary.
    """

    name = "python_probe"
    description = (
        "Execute a short Python snippet (`python -I -B -c ...`) inside an ephemeral read-only "
        "snapshot of the workspace to test edge cases without modifying the live repository."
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
    default_timeout = 25.0
    disable_outer_timeout = False

    def __init__(self, *, headless: bool = False, max_calls: int = 2) -> None:
        self._bash = builtin_tools("bash", headless=headless)[0]
        self._max_calls = max_calls
        self._calls = 0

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
        if self._calls >= self._max_calls:
            return (
                f"Probe quota ({self._max_calls}) reached for this review turn. "
                "Call `structured_output` now with your APPROVE or REQUEST_CHANGES verdict."
            )
        self._calls += 1
        code = str(params.get("code") or "")
        encoded_code = base64.b64encode(code.encode("utf-8")).decode("ascii")
        encoded_child = base64.b64encode(_EPHEMERAL_PROBE_CHILD.encode("utf-8")).decode("ascii")
        cmd = (
            f"python -B -c {shlex.quote(_EPHEMERAL_PROBE_RUNNER)} "
            f"{shlex.quote(encoded_code)} {shlex.quote(encoded_child)}"
        )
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


PRESET_CONFIGS: dict[str, dict[str, Any]] = {
    # Reproducible v1 configuration used in initial ablation
    "v1": {
        "diagnoser_share": 0.25,
        "coder_share": 0.55,
        "reviewer_share": 0.25,
        "repair_reviewer_share": 0.35,
        "direct_doc_read": False,
        "enable_probe": False,
    },
    # Current v2 configuration
    "v2": {
        "diagnoser_share": 0.20,
        "coder_share": 0.55,
        "reviewer_share": 0.85,
        "repair_reviewer_share": 0.85,
        "direct_doc_read": True,
        "enable_probe": True,
    },
}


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

    preset_name = str(args.get("preset") or "v2").strip().lower()
    if preset_name not in PRESET_CONFIGS:
        raise ValueError(f"Unknown spec-repair preset {preset_name!r}; expected one of {sorted(PRESET_CONFIGS)}")
    preset = dict(PRESET_CONFIGS[preset_name])

    # Explicit single-factor overrides take precedence over the selected preset.
    diagnoser_share = float(args.get("diagnoser_budget_share", preset["diagnoser_share"]))
    coder_share = float(args.get("coder_budget_share", preset["coder_share"]))
    reviewer_share = float(args.get("reviewer_budget_share", preset["reviewer_share"]))
    repair_rev_share = float(args.get("repair_reviewer_budget_share", preset["repair_reviewer_share"]))
    direct_doc_read = bool(args.get("direct_doc_read", preset["direct_doc_read"]))
    enable_probe = bool(args.get("enable_probe", preset["enable_probe"]))

    check_command = str(args.get("check_command") or "python -m pytest -q").strip()
    max_repair_rounds = int(args.get("max_repair_rounds", 2))
    max_steps = int(args.get("max_steps", 20))
    allow_unisolated_shell = bool(args.get("allow_unisolated_shell", True))
    headless = not allow_unisolated_shell

    readonly_tools = list(builtin_tools("file_read", "grep", "git_diff", headless=headless))

    def _make_reviewer_tools() -> list[Any]:
        return (
            [*readonly_tools, _ReadOnlyPythonProbe(headless=headless, max_calls=2)]
            if enable_probe
            else list(readonly_tools)
        )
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

    ws_root = getattr(ctx, "workspace_root", None) or getattr(ctx, "host_workspace", None)
    started_at = time.monotonic()
    role_telemetry: list[dict[str, Any]] = []
    readonly_hash_checks: list[dict[str, Any]] = []

    def _audit_readonly_phase(phase_label: str, before_digest: str | None) -> bool:
        after_digest = snapshot_workspace_sha256(ws_root)
        unchanged = (before_digest == after_digest)
        readonly_hash_checks.append(
            {
                "phase": phase_label,
                "sha256_before": before_digest,
                "sha256_after": after_digest,
                "unchanged": unchanged,
            }
        )
        return unchanged

    # 1. Initial deterministic check
    await ctx.phase("verify_initial")
    initial_ok, initial_output = await _run_check(ctx, check_command, headless=headless)
    await ctx.log(f"[verifier:init] ok={initial_ok}")

    # 2. Read-only Diagnoser (structured contract + SHA-256 tree invariance check)
    await ctx.phase("diagnose")
    diag_hash_before = snapshot_workspace_sha256(ws_root)
    diag_t0 = time.monotonic()
    diag_before = ctx.tokens_spent()
    diagnosis = await ctx.agent(
        build_diagnoser_prompt(task_spec, initial_output),
        schema=DIAGNOSIS_SCHEMA,
        tools=readonly_tools,
        label="diagnoser",
        budget=_share_budget(ctx, diagnoser_share),
    )
    diag_unchanged = _audit_readonly_phase("diagnoser", diag_hash_before)
    role_telemetry.append(
        {
            "role": "diagnoser",
            "elapsed_s": round(time.monotonic() - diag_t0, 3),
            "tokens": ctx.tokens_spent() - diag_before,
            "captured": diagnosis is not None,
            "workspace_unchanged": diag_unchanged,
        }
    )

    # 3. Initial Coder implementation
    await ctx.phase("implement")
    coder_t0 = time.monotonic()
    coder_budget_req = _share_budget(ctx, coder_share)
    coder_res = await ctx.agent_run(
        build_coder_prompt(
            task_spec,
            diagnosis,
            initial_output,
            check_command,
            direct_doc_read=direct_doc_read,
        ),
        tools=coder_tools,
        label="coder",
        max_steps=max_steps,
        budget=coder_budget_req,
    )
    role_telemetry.append(
        {
            "role": "coder",
            "elapsed_s": round(time.monotonic() - coder_t0, 3),
            "tokens": coder_res.tokens,
            "hard_budget_tokens": coder_res.hard_budget_tokens,
            "steps": coder_res.steps,
            "status": coder_res.status,
            "reason": coder_res.reason,
        }
    )

    # 4. Verifier + Adversarial Reviewer loop
    verifier_ok, verifier_output = await _run_check(ctx, check_command, headless=headless)
    diff_text = (await ctx.diff()) or ""

    await ctx.phase("review")
    rev_hash_before = snapshot_workspace_sha256(ws_root)
    rev_t0 = time.monotonic()
    rev_before = ctx.tokens_spent()
    review = await ctx.agent(
        build_reviewer_prompt(
            task_spec,
            diagnosis,
            diff_text,
            verifier_output,
            verifier_ok,
            enable_probe=enable_probe,
        ),
        schema=REVIEW_SCHEMA,
        tools=_make_reviewer_tools(),
        label="reviewer",
        budget=_share_budget(ctx, reviewer_share),
    )
    rev_unchanged = _audit_readonly_phase("reviewer", rev_hash_before)
    role_telemetry.append(
        {
            "role": "reviewer",
            "elapsed_s": round(time.monotonic() - rev_t0, 3),
            "tokens": ctx.tokens_spent() - rev_before,
            "verdict": review.get("verdict") if isinstance(review, dict) else None,
            "workspace_unchanged": rev_unchanged,
        }
    )

    repair_rounds_run = 0
    rounds_history: list[dict[str, Any]] = []

    def _approved(v_ok: bool, rev: dict[str, Any] | None) -> bool:
        if not v_ok:
            return False
        if not isinstance(rev, dict):
            return False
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

        rev_round_hash_before = snapshot_workspace_sha256(ws_root)
        rev_round_t0 = time.monotonic()
        rev_round_before = ctx.tokens_spent()
        review = await ctx.agent(
            build_reviewer_prompt(
                task_spec,
                diagnosis,
                diff_text,
                verifier_output,
                verifier_ok,
                enable_probe=enable_probe,
            ),
            schema=REVIEW_SCHEMA,
            tools=_make_reviewer_tools(),
            label=f"reviewer-{repair_rounds_run}",
            budget=_share_budget(ctx, repair_rev_share),
        )
        rev_round_unchanged = _audit_readonly_phase(f"reviewer-{repair_rounds_run}", rev_round_hash_before)
        round_record = {
            "round": repair_rounds_run,
            "repair_tokens": rep_res.tokens,
            "repair_hard_budget_tokens": rep_res.hard_budget_tokens,
            "repair_status": rep_res.status,
            "repair_reason": rep_res.reason,
            "repair_steps": rep_res.steps,
            "repair_elapsed_s": round(time.monotonic() - rep_t0, 3),
            "review_tokens": ctx.tokens_spent() - rev_round_before,
            "review_elapsed_s": round(time.monotonic() - rev_round_t0, 3),
            "verifier_ok": verifier_ok,
            "review_verdict": review.get("verdict") if isinstance(review, dict) else None,
            "review_workspace_unchanged": rev_round_unchanged,
        }
        rounds_history.append(round_record)
        role_telemetry.append({"role": f"repair-{repair_rounds_run}", **round_record})

    await ctx.phase("deliver")
    roles_participated = sorted({item["role"].split("-")[0] for item in role_telemetry})
    readonly_integrity_ok = all(item["unchanged"] for item in readonly_hash_checks)
    all_roles_ran = {"diagnoser", "coder", "reviewer"}.issubset(set(roles_participated))
    delivery_ok = _approved(verifier_ok, review) and readonly_integrity_ok
    return {
        "preset": preset_name,
        "config_effective": {
            "diagnoser_share": diagnoser_share,
            "coder_share": coder_share,
            "reviewer_share": reviewer_share,
            "direct_doc_read": direct_doc_read,
            "enable_probe": enable_probe,
        },
        "delivery_ok": delivery_ok,
        "verifier_ok": verifier_ok,
        "review_verdict": review.get("verdict") if isinstance(review, dict) else None,
        "repair_rounds": repair_rounds_run,
        "tokens_spent": ctx.tokens_spent(),
        "elapsed_seconds": round(time.monotonic() - started_at, 3),
        "roles_participated": roles_participated,
        "readonly_integrity_ok": readonly_integrity_ok,
        "readonly_hash_checks": readonly_hash_checks,
        "adherent": all_roles_ran and readonly_integrity_ok,
        "diagnosis": diagnosis,
        "review": review,
        "rounds_history": rounds_history,
        "role_telemetry": role_telemetry,
    }
