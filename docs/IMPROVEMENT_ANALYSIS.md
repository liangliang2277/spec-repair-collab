# Framework Improvement Analysis: Weave Node-Level Progress Tracking

## 1. Problem Statement

OpenCollab's built-in `weave` workflow (`opencollab/builtin_workflows/weave/`) combines ordered task groups with bounded repair (`max_repair_rounds`, default `3`) and stagnation early-stopping (`stagnant_round_limit`, default `2`).

However, `WeaveAdapter.verify()` previously derived `progress_markers` solely at the **command level** (`row["ok"] == True`). When a repository is verified by a single pytest command (e.g. `python -m pytest tests/ -q`), partial progress across multiple failing tests is completely invisible: `progress_markers` stays `()` until 100% of tests pass. As a result, `stagnant_round_limit=2` prematurely terminates repair after Round 2 even when every round fixes real tests.

## 2. Implemented Change

Branch: `fix/weave-pytest-node-progress` in `OpenCollab`:
- `opencollab/builtin_workflows/weave/_execution.py`:
  - Added `_passed_pytest_nodes(output)` to parse unique `PASSED <nodeid>` lines already emitted by Weave's `-rap` reporting flag.
  - Populated `row["passed_nodes"]` when a pytest command executes without timeout or output truncation.
- `opencollab/builtin_workflows/weave/__init__.py`:
  - Updated `WeaveAdapter.verify()` to include `f"{row['command']}::{node}"` markers alongside whole-command markers.
  - Updated `WeaveAdapter.improved(before, after)` to require **both** at least one newly passing marker **and** strictly larger total passing marker count (`len(after_markers) > len(before_markers)`), preventing oscillation (`{A} -> {B} -> {A}`) or net regressions (`3/4 -> 2/4`) from resetting `stagnant_rounds`.
- `tests/workflows/test_weave_execution.py`:
  - Added regression tests for both monotonic incremental repair (`1/4 -> 2/4 -> 3/4 -> 4/4`) and oscillation stagnation detection (`{a} -> {b} -> {a}`).

## 3. Quantitative Before / After Comparison

### 3.1 Deterministic Offline Three-Scenario Benchmark (`scripts/repro_weave_issue.py`)

Measured with `max_repair_rounds=3`, `stagnant_round_limit=2`, single pytest command over 4 tests:

| Scenario | Metric | Before Fix (`v0.9.6`) | After Fix | Delta / Verdict |
| --- | --- | --- | --- | --- |
| **1. Incremental Repair** (`1/4 -> 2/4 -> 3/4 -> 4/4`) | `delivery_ok` | `False` | **`True`** | **Fixed** (rescued from premature abort) |
| | `repair_stop_reason` | `rounds_without_observable_progress` | **`passed`** | Reached full pass |
| | `repair_rounds_executed` | `2` (aborted early) | `3` | Used allowed 3rd round |
| | `observable_progress` | `[False, False]` | `[True, True, True]` | Accurate per-round signal |
| | `total_tokens` | `225` (wasted / failed) | `300` (succeeded) | +75 tokens to achieve full delivery |
| **2. True Stagnation** (`1/4 -> 1/4 -> 1/4`) | `delivery_ok` | `False` | `False` | Unchanged |
| | `repair_stop_reason` | `rounds_without_observable_progress` | `rounds_without_observable_progress` | Budget protection preserved |
| | `repair_rounds_executed` | `2` | `2` | Zero extra token waste |
| **3. Oscillation** (`{add} -> {sub} -> {add}`) | `delivery_ok` | `False` | `False` | Unchanged |
| | `repair_stop_reason` | `rounds_without_observable_progress` | `rounds_without_observable_progress` | Oscillation caught by cardinality guard |
| | `repair_rounds_executed` | `2` | `2` | Zero extra token waste |

### 3.2 Live `deepseek-chat` Multi-Round Repair Benchmark (`scripts/live_weave_before_after.py`, 3 Repeats Each)

The before variant is a subclass that recreates the old `verify` and `improved` methods while running on the patched checkout. Both variants share the patched command execution path. A one-file-write-per-session wrapper forces incremental repair. This tests the progress logic under controlled conditions, rather than comparing two independent source checkouts.

Evaluated on a 4-module buggy Python package (`ops/op_a.py`..`op_d.py`) verified by a single command `python -m pytest tests/test_ops.py -q`, under a 1-file-patch-per-session incremental repair constraint (`max_repair_rounds=3`, `stagnant_round_limit=2`):

| Variant | Repeats | `delivery_ok` Rate | Avg Repair Rounds | `observable_progress` Trajectory | Avg Latency (s) | Avg Tokens |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| **Before Fix (`v0.9.6`)** | 3 | **0/3 (0.0%)** | 2.0 | `[False, False]` (all 3 aborted early) | 14.02 ± 1.57 | 28,226 ± 1,775 |
| **After Fix (`fix/weave-pytest-node-progress`)** | 3 | **3/3 (100.0%)** | **3.0** | **`[True, True, True]` (all 3 passed)** | 19.87 ± 2.26 | 40,413 ± 3,057 |

Raw JSON logs: [`results/weave_live_deepseek_ablation.json`](../results/weave_live_deepseek_ablation.json).

## 4. Benefits & Limitations (收益与不足)

### Benefits (收益)
1. **Eliminates false-stagnation aborts on single-command pytest suites**: Rescues live multi-round `deepseek-chat` repair delivery from **0% (0/3) to 100% (3/3)** without forcing users to manually split test suites into dozens of separate `check_commands`.
2. **Zero extra execution cost**: Reuses the `-rap` summary lines that Weave already requests from pytest — adds zero extra subprocess calls or LLM prompt overhead.
3. **Oscillation-safe**: The strict cardinality growth check (`len(after_markers) > len(before_markers)`) protects token budgets against ping-pong regressions that naive set-difference (`set(after) - set(before)`) would miss.
4. **Architecture-clean**: Keeps all 4 `import-linter` contracts intact (`bootstrap > adapters > application > domain`, public modules never reach into adapters/domain) and passes `ruff check` + all 78 tests in `test_weave_execution.py`.

### Limitations & Future Work (不足与改进空间)
1. **Runner coverage**: Currently extracts per-node markers only for `pytest` (`-rap`). Other runners supported by OpenCollab's evidence parser (Go `--- PASS:`, Django `unittest`) and custom `expected_output` probes still report command-level granularity only.
2. **Multi-round cycle > 2 (`A -> B -> A` across 3 rounds with intermediate drop)**: Comparing only adjacent `(before, after)` prevents `1 -> 1` swaps, but if a run went `2 passing -> 1 passing (stagnant=1) -> 2 passing (same 2 tests as round 0!)`, adjacent comparison `1 -> 2` would treat recovering back to `2` as progress. Tracking a run-wide high-water mark (`max_passing_count` or cumulative `best_marker_set`) inside `_WeaveRun.repair()` would close even multi-step regression-recovery cycles.
3. **Syntax / collection error recovery**: If a round fixes an import/syntax error that unlocks test collection (`0` collected → `0` passing, `4` failing), passing marker count stays `0 -> 0` and still counts toward `stagnant_rounds`.
