# Issue Draft for `RISE-X-Lab/OpenCollab`

> **Suggested Title**:
> `bug(weave): single-command pytest checks lose node-level progress markers, causing stagnant_round_limit to prematurely abort incremental repair`

---

## Summary

In `opencollab/builtin_workflows/weave/__init__.py`, `WeaveAdapter.verify()` populates `WeaveCheck.progress_markers` exclusively with commands whose aggregate `row["ok"]` is `True`:

```python
# opencollab/builtin_workflows/weave/__init__.py
tuple(row["command"] for row in rows if row["ok"])
```

However, for any pytest check command covering multiple test cases (including the single-command example in `weave()`'s own docstring, `"python -m pytest tests/test_parser.py -q"`), Weave already appends `-rap` via `_CommandProbe.with_pass_reporting(...)` so pytest prints every passing test node (`PASSED <nodeid>`) even when other tests fail.

Because `row["ok"]` remains `False` until **all** tests in that command pass simultaneously, `progress_markers` stays empty `()` across every partial-fix repair round. Consequently, `WeaveAdapter.improved(before, after)` always returns `False` on partial progress, and `WeaveConfig.stagnant_round_limit` (default `2`) prematurely aborts the repair loop with `repair_stop_reason="rounds_without_observable_progress"` **before** `max_repair_rounds` (default `3`) can complete — even when every repair round monotonically fixes real tests (e.g., `1/4 -> 2/4 -> 3/4 -> 4/4`).

---

## Environment

- **OpenCollab version**: `0.9.6` (base commit `0d041faca476124d27f9e1d8ce9090decbfc166b`)
- **OS**: Ubuntu Linux 6.6 (WSL2 x86_64)
- **Python**: `3.10.12`, `pytest 9.0.3`

---

## Minimal Deterministic Reproduction (Zero API Required)

Run `scripts/repro_weave_issue.py` from the companion project against an unmodified OpenCollab `v0.9.6` checkout (replace this sentence with the public repository URL when filing the issue):

- A 4-test pytest suite (`test_add`, `test_sub`, `test_mul`, `test_div`) verified via a single command: `python -m pytest tests/test_calc.py -q`.
- `WeaveConfig(max_repair_rounds=3, stagnant_round_limit=2)` (the framework defaults).
- A deterministic mock LLM fixes one function per session:
  - Initial group: `1/4` passing (`test_add`)
  - Repair round 1: `2/4` passing (`test_add`, `test_sub`) — **+1 test fixed**
  - Repair round 2: `3/4` passing (`test_add`, `test_sub`, `test_mul`) — **+1 test fixed**
  - Repair round 3: `4/4` passing (all tests pass!)

### Observed Output (Before Fix)

```json
{
  "scenario": "incremental_repair_1_to_4",
  "delivery_ok": false,
  "repair_stop_reason": "rounds_without_observable_progress",
  "repair_rounds_executed": 2,
  "observable_progress_per_round": [false, false],
  "stagnant_counts_per_round": [1, 2],
  "final_progress_markers": [],
  "total_tokens": 225
}
```

Round 3 is never attempted even though both Round 1 and Round 2 made parser-verified test progress and `max_repair_rounds=3` still had budget and rounds remaining.

---

## Root Cause

1. `opencollab/builtin_workflows/weave/_execution.py` (`_verify_commands`) runs pytest with `-rap` and retains `row["test_records"]`, but only records target-level `verified: bool` (which is `False` whenever `exit_code != 0`) and discards individual `PASSED <nodeid>` lines from stdout.
2. `opencollab/builtin_workflows/weave/__init__.py` (`WeaveAdapter.verify`) only populates `progress_markers` from whole-command `row["ok"]`, making partial progress inside a multi-test command invisible to `improved(before, after)`.

---

## Proposed Fix & Oscillation Trade-off

1. In `_verify_commands`, when a pytest check executes cleanly without output truncation or timeout, extract unique passing node IDs (`PASSED <nodeid>`) from the `-rap` output into `row["passed_nodes"]`.
2. In `WeaveAdapter.verify()`, include both whole-command markers (`row["command"]` when `row["ok"]`) and per-node markers (`f"{row['command']}::{node}"` for `node in row.get("passed_nodes", ())`) in `WeaveCheck.progress_markers`.
3. **Oscillation Guard in `WeaveAdapter.improved(before, after)`**:
   Naive set-difference (`bool(set(after) - set(before))`) would allow an oscillating repair agent (`{test_a}` -> `{test_b}` -> `{test_a}`) to bypass `stagnant_round_limit` indefinitely. Requiring **strict net growth** in passing markers:
   ```python
   def improved(self, before: WeaveCheck, after: WeaveCheck) -> bool:
       if after.passed:
           return True
       before_markers = set(before.progress_markers)
       after_markers = set(after.progress_markers)
       return bool(after_markers - before_markers) and len(after_markers) > len(before_markers)
   ```
   ensures:
   - Monotonic incremental repair (`1/4 -> 2/4 -> 3/4 -> 4/4`) is recognized as progress and completes on Round 3 (`delivery_ok=True`).
   - True stagnation (`1/4 -> 1/4 -> 1/4`) still halts at `stagnant_round_limit=2`.
   - Oscillation (`{test_a} -> {test_b} -> {test_a}`) and net regressions (`3/4 -> 2/4`) are rejected as non-progress and still halt at `stagnant_round_limit=2`.

### Verified Output (After Fix)

- `incremental_repair_1_to_4`: `delivery_ok=True`, `repair_stop_reason="passed"`, `repair_rounds_executed=3`, `observable_progress=[True, True, True]`.
- `true_stagnation_1_1_1`: `delivery_ok=False`, `repair_stop_reason="rounds_without_observable_progress"`, `repair_rounds_executed=2`.
- `oscillation_add_vs_sub`: `delivery_ok=False`, `repair_stop_reason="rounds_without_observable_progress"`, `repair_rounds_executed=2`.
- The 78 tests in `tests/workflows/test_weave_execution.py`, `ruff check`, and `lint-imports` passed in the recorded local validation; the full OpenCollab test suite was not established by this evidence.
