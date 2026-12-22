# Spec-Repair-Collab: 基于 OpenCollab 的多智能体代码修复与评审实验

本项目基于 [RISE-X-Lab/OpenCollab](https://github.com/RISE-X-Lab/OpenCollab)（`v0.9.6`）构建，面向软件工程多缺陷与跨模块代码修复场景，设计了诊断、编码、验证、评审分工的多智能体工作流（`spec-repair`）。在 13 个自建评测任务上，每种配置重复运行 3 次，记录效果、耗时及估算成本；另进行了 4 组共 24 次运行的逐级配置对照，其中 23 次保留了去敏 trace 与补丁，1 次评测超时。项目还复现并改进了 OpenCollab 内置 Weave 工作流的一个渐进修复问题。

---

## 1. 多智能体分工与协作架构

工作流为诊断角色配置文件只读工具，为编码角色配置读写和测试工具，为评审角色配置只读文件工具与动态探针 `python_probe`。

### 只读边界与工作区防篡改机制
- **`python_probe` 的防误写措施**：在 [workflows/spec_repair.py](workflows/spec_repair.py) 中，`_ReadOnlyPythonProbe` 将工作区复制到 `/tmp/oc_ro_probe_*` 临时目录、剥离写权限位（`0444/0555`）、以 `python -I -B` 运行，并注册 CPython 审计钩子拦截部分 Python 文件与进程操作，执行结束后清理副本。这些措施不能拦截所有底层库写入，也不能阻止代码访问副本外的绝对路径。
- **工作区 SHA-256 摘要核验**：工作流在 `Diagnoser` 与 `Reviewer` 执行前后计算未忽略文件的内容摘要（`readonly_hash_checks`）。现有测试只验证 `pathlib.write_text` 被拦截及该测试中工作区摘要不变；摘要忽略 `.git`、缓存文件，并在读取失败时跳过文件，不能证明整个工作区不可变。
- **边界说明**：探针仍在同一 OS 用户权限下运行，不构成只读安全边界；只能用于可信代码仓库。若要保证评审无法修改真实工作区，需要文件系统只读挂载等 OS 级隔离。

```mermaid
flowchart LR
    Repo["Buggy Repo + Issue/Spec"] --> V0["Verifier (Deterministic)<br/>pytest -rap initial check"]
    V0 --> D["Diagnoser (READ-ONLY + SHA-256)<br/>file_read / grep / git_diff<br/>-> DIAGNOSIS_SCHEMA"]
    D --> C["Coder (READ+WRITE+BASH)<br/>file_write / apply_patch / bash"]
    C --> V1["Verifier (Deterministic)<br/>pytest -rap check"]
    V1 --> R["Adversarial Reviewer (+ Ephemeral Probe + SHA-256 check)<br/>file_read / grep / git_diff / python_probe<br/>-> REVIEW_SCHEMA"]
    R -- "verifier_ok && APPROVE" --> Done["Verified Delivery"]
    R -- "Failed or REQUEST_CHANGES<br/>(round < max_repair_rounds)" --> Rep["Repair Coder (Fresh Session)<br/>bounded budget & steps"]
    Rep --> V1
```

### 角色职责与权限设计
| 角色 | 授予工具 | 权限与核验方式 | 交接契约 |
| --- | --- | --- | --- |
| **Diagnoser** | `file_read`, `grep`, `git_diff` | 仅只读文件工具 + 前后工作区 SHA-256 核验 | `DIAGNOSIS_SCHEMA`（根因假设、目标文件、修复步骤、边界清单） |
| **Coder** | `file_read`, `file_write`, `apply_patch`, `grep`, `git_diff`, `bash` | 读写 + 测试 | 阅读源码与规范文档，实现最小通用修复并运行可见测试 |
| **Verifier** | `evidence_tools("bash")` + `with_pass_reporting` | 脚本执行可见测试 | 解析 pytest 退出码与通过证据 |
| **Adversarial Reviewer** | `file_read`, `grep`, `git_diff`, `python_probe` | 文件工具只读；Python 探针有防误写措施与前后摘要检查，但没有 OS 级只读隔离 | 动态构造边界输入，输出 `REVIEW_SCHEMA`（`APPROVE` / `REQUEST_CHANGES`） |
| **Repair Coder** | 同 Coder（独立新鲜会话，受控子预算） | 有界迭代修复 | 针对失败测试与 Reviewer 阻塞项执行靶向修复 |

> 仓库另提供 Cooperative Team 配置 [`team.yaml`](team.yaml)，用于展示另一种角色拓扑；它没有 `python_probe`，也不是主实验使用的工作流。

---

## 2. 目录结构

```text
spec-repair-collab/
├── workflows/spec_repair.py           # @workflow("spec-repair") 核心工作流、v1/v2 预设、动态探针与 SHA-256 摘要检查
├── team.yaml                          # 独立的 OpenCollab Team YAML 示例
├── src/spec_repair_collab/
│   ├── schemas.py                     # Diagnoser / Reviewer 结构化 JSON Schema 契约
│   ├── prompts.py                     # 各角色提示词模板（同时保留 v1 / v2 变体以支持配置对照）
│   ├── metrics.py                     # Token 成本估算器 + OpenCollab JSONL Trace 审计器
│   └── benchmarks.py                  # 基准任务加载、独立 Git 沙箱物化、Visible + Held-out 双套评测
├── benchmarks/                        # 13 个自建 Python 修复基准任务
│   ├── 01_interval_scheduler/ .. 06_dep_resolver/              # 6 个单模块多缺陷算法/系统组件任务
│   ├── 07_multi_file_billing_ledger/ .. 08_multi_file_workflow_dag/  # 2 个跨文件复杂业务/调度不变量任务
│   ├── 09_symptom_auth_session/ .. 11_symptom_config_loader/   # 3 个模拟症状型 Issue（不变量隐含于仓库文档）
│   └── 12_url_ssrf_validator/ .. 13_csv_formula_exporter/      # 2 个低规格提示安全边界加固任务（SSRF / CSV 注入）
├── scripts/
│   ├── run_eval.py                    # 统一并发评测驱动（支持 v1/v2 预设、配置开关与 --save-artifacts-dir）
│   ├── run_single_factor_ablation.py  # v1 -> v2 四组逐级配置对照脚本（成功评测时归档 trace 与 patch）
│   ├── analyze_results.py             # 自动汇总均值±标准差 Markdown 报告
│   ├── merge_and_summarize.py         # 实验批次整合与消融统计脚本
│   ├── repro_weave_issue.py           # 零 API 确定性复现 OpenCollab Weave 框架缺陷脚本
│   └── live_weave_before_after.py     # 真实 LLM 在线验证 Weave 改进前后效果脚本
├── docs/
│   ├── ISSUE_DRAFT.md                 # 提交至 RISE-X-Lab/OpenCollab 的完整 Issue 报告
│   ├── IMPROVEMENT_ANALYSIS.md        # Weave 框架改进前后对比与收益/不足分析
│   └── opencollab_weave_fix.patch     # OpenCollab `fix/weave-pytest-node-progress` 补丁副本
├── tests/                             # 离线单元测试、探针防篡改测试与 Mock LLM 端到端回归测试
└── results/
    ├── eval_results.json              # 主实验 117 次运行原始记录
    ├── eval_summary.md                # 主实验逐任务汇总表
    ├── ablation_single_factor_v1_to_v2.json   # 24 次逐级配置尝试记录（含 1 次超时）
    └── traces/ablation_v1_to_v2/      # 23 次完成运行的去敏 orchestration.jsonl、workflow_output.json 与 final.patch
```

---

## 3. 运行方法

> **环境要求**：OpenCollab 本地文件适配器依赖 Linux/macOS POSIX 原语（`fcntl.flock`、`O_NOFOLLOW`、`renameat2`）。Windows 下请在 **WSL2 (Ubuntu)** 中运行。

### 3.1 安装与离线测试验证
```bash
# 1. 在 OpenCollab 仓库安装依赖（Python >= 3.10）
cd /path/to/OpenCollab
uv sync --locked --extra dev
source /path/to/OpenCollab/.venv/bin/activate

# 2. 后续命令均在这个已激活的环境中执行
cd /path/to/spec-repair-collab
PYTHONPATH=src OPENCOLLAB_WORKFLOWS_DIR=workflows opencollab workflow list --workspace .
opencollab team show --team-config team.yaml
PYTHONPATH=src python -m pytest -v
```

### 3.2 运行真实 LLM 对比实验与归档 Trace
保持 3.1 中的虚拟环境已激活，在 `OpenCollab/configs/.env` 中配置模型（本项目实验使用 `deepseek-chat`，`temperature=0.2`）：
```bash
OPENCOLLAB_CONFIG_FILE=/path/to/OpenCollab/configs/.env \
PYTHONPATH=src python scripts/run_eval.py \
  --modes simple_oneshot single spec_repair \
  --repeats 3 \
  --budget 220000 \
  --concurrency 4 \
  --save-artifacts-dir results/traces/custom_run \
  --output results/eval_results.json

python scripts/analyze_results.py results/eval_results.json --out results/eval_summary.md

# 在当前代码上重新运行四组配置对照；写入新路径，保留历史证据
OPENCOLLAB_CONFIG_FILE=/path/to/OpenCollab/configs/.env \
PYTHONPATH=src python scripts/run_single_factor_ablation.py \
  --repeats 3 --concurrency 4 \
  --output results/ablation_after_review_fix.json \
  --traces-dir results/traces/ablation_after_review_fix
```

### 3.3 复现 OpenCollab Weave 框架缺陷与验证改进
保持 3.1 中的虚拟环境已激活。复现“改进前”结果时，虚拟环境需指向未修复的 `v0.9.6` 源码；复现“改进后”结果时，需指向包含补丁的源码。不要在包含补丁的环境里把一次运行称作改进前结果。
```bash
# 1. 零 API 确定性复现（涵盖单调递增修复、真停滞、修A破B震荡 3 种场景）
python scripts/repro_weave_issue.py --json-out results/weave_repro_after.json

# 2. 真实 DeepSeek 在线多轮修复前后对照（3 次重复）
OPENCOLLAB_CONFIG_FILE=/path/to/OpenCollab/configs/.env \
python scripts/live_weave_before_after.py --repeats 3
```

---

## 4. 实验结果与分析

所有实验统一固定模型为 **`deepseek-chat`**（`OPENCOLLAB_TEMPERATURE=0.2`），每个任务均由**可见测试（`tests/test_visible.py`）**与**隐藏测试（`heldout/test_heldout.py`，运行期间对智能体完全不可见）**双重评判，每个配置在全部 **13 个任务上独立重复运行 3 次**。

这 13 个任务均为本项目自建；任务描述中的 `GitHub Issue #...` 和 `Security Issue #...` 是模拟场景编号，不对应真实上游 issue。原始提示保留在 `benchmarks/*/task.json`，以便复现已记录的运行。

### 4.1 主实验：三层基线与多智能体整体对比（13 Tasks × 3 Repeats = 117 Runs）

- **`simple_oneshot`（简单单轮基线）**：仅授予文件读写与搜索工具（无 `bash` 反复自测循环，`max_steps=6`），衡量单次推理修补能力。
- **`single`（OpenCollab 内置 `Single2` 强单智能体基线）**：完整读写 + `bash` 测试循环（`max_steps=20`）。
- **`spec_repair`（本项目 `v2` 多智能体工作流）**：`Diagnoser` + `Coder` + 确定性 `Verifier` + 带动态探针 `python_probe` 的 `Adversarial Reviewer` + 有界 `Repair`。

| Mode | Runs | Visible Pass | Held-out Pass | Avg Latency (s) | Avg Tokens | Est. Cost / Run (USD) | Est. Total Cost (39 Runs) | Role Participation* |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `simple_oneshot` (简单单轮基线) | 39 | 36/39 (92.3%) | **36/39 (92.3%)** | 13.24 ± 4.18 | 32,505 ± 8,138 | \$0.0155 | \$0.6053 | N/A |
| `single` (`Single2` 强单智能体基线) | 39 | 39/39 (100.0%) | **39/39 (100.0%)** | 13.73 ± 7.23 | 47,683 ± 30,418 | \$0.0228 | \$0.8880 | N/A |
| `spec_repair` (Ours, `v2`) | 39 | 39/39 (100.0%) | **39/39 (100.0%)** | 35.81 ± 8.79 | 110,636 ± 37,863 | \$0.0528 | \$2.0603 | **39/39 (100.0%)** |

\* 主实验 39/39 的 `Role Participation` 表示三个角色均按工作流顺序启动，它不等同于 OpenCollab 论文在自主路由 Team 模式中定义的 Adherence 指标。主实验在探针、摘要核验和空评审拒绝逻辑修改前完成，不能用旧得分证明当前代码能完成评审或满足隔离要求。成本按总 Token 的 75% 输入、25% 输出及脚本内固定单价估算，并非供应商账单。任务和隐藏测试均由本项目编写，结果不能直接推广到外部基准。

> 完整逐任务明细见 [`results/eval_summary.md`](results/eval_summary.md) 与原始数据 [`results/eval_results.json`](results/eval_results.json)。`simple_oneshot` 在 `03_expr_evaluator` 仅通过 1/3，在 `07_multi_file_billing_ledger` 通过 2/3；`Single2` 和 `spec_repair` 在这两项均通过 3/3。

### 4.2 逐级配置对照与 Trace 核查（`v1 → v2`，24 次尝试）

早期对比中 `v1`（2/6）到 `v2`（6/6）同时改变了预算、提示词与探针工具，无法归因。后来在任务 `10_symptom_order_book` 与 `11_symptom_config_loader` 上进行了 4 组逐级配置对照，每组计划 6 次，共有 24 条记录；其中 23 次完成评测并将去敏后的 `orchestration.jsonl`、`workflow_output.json` 与 `final.patch` 归档在 [`results/traces/ablation_v1_to_v2/`](results/traces/ablation_v1_to_v2/)，另 1 次隐藏测试超时，只留下错误记录（汇总数据见 [`results/ablation_single_factor_v1_to_v2.json`](results/ablation_single_factor_v1_to_v2.json)）。本次 `A0` 的 5 次完成评测中通过 4 次，与早期 2/6 的结果不同；小样本波动值得保留。各组变化并未严格做到每次只改一个变量：

| 配置组 | 相对上一组的变化 | 完成评测 | Visible Pass | Held-out Pass | 角色启动且摘要一致 | 平均耗时 (s)* | 平均 Tokens* |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `A0_v1_repro` | `v1` 预设，140k 总预算 | 5/6 | 5/5 | 4/5 | 5/5 | 34.56 | 87,444 |
| `A1_budget_only` | 总预算 140k→220k，Coder 份额 0.55→0.65 | 6/6 | 5/6 | 5/6 | 6/6 | 54.79 | 158,213 |
| `A2_budget_plus_doc` | 加入文档直读提示词 | 6/6 | 6/6 | 4/6 | 6/6 | 49.53 | 149,796 |
| `A3_v2_with_probe` | 开启探针，且切换到 `v2` 预设：诊断份额 0.25→0.20、评审份额 0.25→0.35、修复后评审份额 0.35→0.45 | 6/6 | 6/6 | 6/6 | 6/6 | 54.82 | 155,966 |

\* 平均值只计算完成评测的运行。`A0_v1_repro` 在任务 10 第 2 次隐藏测试时发生 `TimeoutError`，没有得分和 trace 归档；不能将它当作测试未通过。其余 23 次完成运行的 `readonly_integrity_ok` 均为 `true`，但该字段只覆盖摘要函数检查的文件范围，不能证明任意 Python 代码无法改动工作区。当前数据不能分别估计总预算、Coder 份额或探针本身的独立效果。

#### 归档 Trace 核查发现
直接检查 `results/traces/ablation_v1_to_v2/*/workflow_output.json` 暴露了两条仅看汇总表容易忽略的现象：
1. **证实了预算截断机制**：在多个样本中（例如 [`11_symptom_config_loader__A2_budget_plus_doc__r2/workflow_output.json`](results/traces/ablation_v1_to_v2/11_symptom_config_loader__A2_budget_plus_doc__r2/workflow_output.json)），`coder` 确实在步数未满时被 OpenCollab 保守输入预留机制中止：`status="stopped"`，`reason="budget exhausted before model call: conservative input reservation requires 23964 of 18762 remaining tokens, leaving no output headroom"`。
2. **评审结论缺失及后续修复**：检查这 23 份旧运行的 `workflow_output.json`，`review` 均为 `null`；当时版本的 `_approved()` 在可见测试通过时仍会放行。`A3` 的 6 份 trace 中，只有 4 份记录了 `python_probe` 的实际调用。这些旧数据不能证明每次都完成了独立对抗评审，也不能把 `A3` 的 6/6 与 `A2` 的 4/6 归因于探针。当前代码已改为只接受明确的 `APPROVE`，并有离线回归测试；修改后的在线结果单列于 4.2.1 节，本表通过率仅对应修改前的工作流。

### 4.2.1 修复空评审放行与评审预算后的在线复测（3 任务，全量归档）

在修复 `_approved()` 拒绝 `review is None` 的基础上，我们进一步精简了 Reviewer 提示词（不再重复注入完整诊断全文）、改为每轮评审独立创建 `python_probe` 实例（真正做到**每轮最多 2 次探针配额**），并将 `v2` 的 `reviewer_share` 提高至 `0.85`。随后在 `deepseek-chat`（`budget=260000`）上对 3 个代表性任务各运行 1 次（原始记录见 [`results/post_fix_review_verification.json`](results/post_fix_review_verification.json)，完整 trace 归档于 [`results/traces/post_fix_review_verification/`](results/traces/post_fix_review_verification/)）：

| 任务 | Visible / Held-out | `review_verdict` | `delivery_ok` | `readonly_integrity_ok` | Tokens |
| --- | --- | --- | --- | --- | ---: |
| `01_interval_scheduler` | True / True (4/4) | **`APPROVE`** | **`True`** | `True` | 69,145 |
| `10_symptom_order_book` | True / True (3/3) | **`APPROVE`** | **`True`** | `True` | 188,822 |
| `11_symptom_config_loader` | True / True (3/3) | **`APPROVE`** | **`True`** | `True` | 176,531 |

复测表明：这 3 个任务（含 2 个多文件症状型任务）均在预算内完成了评审并输出明确的 `APPROVE`，`delivery_ok` 均为 `True`（3/3），且工作区前后 SHA-256 摘要校验均为 `True`。说明：该复测为 3 任务 × 1 次重复的定向验证，不能直接等同于对全部 13 个任务重跑 39 次的统计结论；评测 JSON 的 `status="completed"` 与 `adherent=true` 仍不能代替 `workflow_output.json` 中的 `delivery_ok`。

### 4.3 与 `Single2` 的比较
本次实验观察到以下成本与效果权衡：
- 在 13 个自建任务上，`simple_oneshot` 通过 36/39，`spec_repair` 通过 39/39；样本量及任务来源不足以证明更广泛场景的优势。
- `Single2` 同样通过 39/39，平均使用 47.7k Token 和 13.7 秒；`spec_repair v2` 分别为约 2.32 倍 Token 和 2.61 倍耗时。这表明在当前自建中小仓库任务集上，尚未测出多智能体相对具备完整 `bash` 循环的强单智能体的通过率优势；同时 4.2 节的 trace 核查也说明，多智能体编排中子预算分配与结构化输出回退策略会直接影响真实协作质量。

---

## 5. OpenCollab 框架问题反馈（Issue）

在源码审计与测试 OpenCollab `v0.9.6` 内置 `weave` 工作流（`opencollab/builtin_workflows/weave/`）时，发现一个可能使多轮渐进式修复提前终止的问题：

- **根因定位**：
  1. `opencollab/builtin_workflows/weave/_execution.py` 在执行识别出的 pytest 检查命令时，已通过 `with_pass_reporting` 自动追加 `-rap`，使 pytest 在即使存在失败用例时也会打印每一个通过节点（`PASSED <nodeid>`）。
  2. 但 `opencollab/builtin_workflows/weave/__init__.py` 的 `WeaveAdapter.verify()` 在构造 `WeaveCheck.progress_markers` 时仅写了：
     `tuple(row["command"] for row in rows if row["ok"])`
  3. 这导致当用户按官方推荐传入单条 pytest 命令（如 `"python -m pytest tests/ -q"`）时，只要命令内还有 1 个测试未通过，`row["ok"]` 即为 `False`，`progress_markers` 恒为空元组 `()`。`WeaveAdapter.improved(before, after)` 在每一轮部分修复后均返回 `False`，触发默认 `stagnant_round_limit=2` 在第 2 轮结束后以 `rounds_without_observable_progress` **提前中止修复循环**，使 `max_repair_rounds=3`（或更高配置）无法发挥作用。
- **完整 Issue 提交文本与复现证据**：见 [`docs/ISSUE_DRAFT.md`](docs/ISSUE_DRAFT.md)。

---

## 6. 框架改进实践与前后对比（离线确定性 + 在线 DeepSeek 双重验证）

我们在本地 OpenCollab 仓库的独立分支 `fix/weave-pytest-node-progress` 上完成了修复（补丁副本见 [`docs/opencollab_weave_fix.patch`](docs/opencollab_weave_fix.patch)），并额外处理了**“修 A 破 B / 修 B 破 A”震荡绕过停滞检测**的二阶边界情况：

1. **提取 pytest 节点级进展标记**：在 `_verify_commands` 中（当命令正常执行、未超时且输出未截断时）从 `-rap` 输出提取唯一通过节点 `row["passed_nodes"]`，并在 `WeaveAdapter.verify()` 中生成 `f"{command}::{node}"` 粒度的 `progress_markers`。
2. **防震荡严格基数守卫**：在 `WeaveAdapter.improved(before, after)` 中要求 `bool(after_markers - before_markers) and len(after_markers) > len(before_markers)`，确保只有**净通过节点数严格增长**才重置停滞计数。
3. **上游检查结果**：本地通过 `tests/workflows/test_weave_execution.py` 全部 78 项测试（含新增 2 项回归测试）、`ruff check` 及 `lint-imports` 4/4 架构契约检查。

### 6.1 零 API 确定性三场景对照（`scripts/repro_weave_issue.py`）

| 测试场景 (`max_repair_rounds=3, stagnant_round_limit=2`) | 改进前 (`OpenCollab v0.9.6`) | 改进后 (`fix/weave-pytest-node-progress`) |
| --- | --- | --- |
| **1. 单调递增修复** (`1/4 -> 2/4 -> 3/4 -> 4/4`) | `delivery_ok=False`（第 2 轮误判停滞提前中止） | **`delivery_ok=True`**（识别每轮节点进展，第 3 轮全部通过） |
| **2. 真实停滞** (`1/4 -> 1/4 -> 1/4`) | `delivery_ok=False`（第 2 轮停滞中止，225 tokens） | `delivery_ok=False`（仍在第 2 轮停滞中止，225 tokens，无退化） |
| **3. 震荡回归** (`{add} -> {sub} -> {add}`) | `delivery_ok=False`（第 2 轮停滞中止，225 tokens） | `delivery_ok=False`（基数守卫成功拦截震荡，第 2 轮中止） |

### 6.2 `deepseek-chat` 在线多轮渐进修复对照（4 模块增量修复 × 3 次重复，`scripts/live_weave_before_after.py`）

该脚本在修复后的源码中，用 `UpstreamV096WeaveAdapter` 子类重建旧版 `verify` 与 `improved` 逻辑作为“改进前”组；两组共用修复后源码里的命令执行路径。因此，这是旧逻辑与新逻辑的控制条件对照，不能等同于在两份独立源码检出上各运行一次。实验还通过工具包装限制每个修复会话只写一个文件，以稳定触发渐进修复场景。

| 版本 | Repeats | `delivery_ok` 通过率 | 实际执行修复轮数 | 每轮 `observable_progress` | 平均耗时 (s) | 平均 Tokens |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| **改进前 (`v0.9.6` 逻辑)** | 3 | **0/3 (0.0%)** | 2.0（全部提前中止） | `[False, False]` | 14.02 ± 1.57 | 28,226 ± 1,775 |
| **改进后 (`after_fix`)** | 3 | **3/3 (100.0%)** | **3.0（跑满完成交付）** | **`[True, True, True]`** | 19.87 ± 2.26 | 40,413 ± 3,057 |

详细收益与局限性分析（如 Go/Django runner 节点粒度扩展、Flaky 测试及跨轮次高水位线优化方向）请参阅 [`docs/IMPROVEMENT_ANALYSIS.md`](docs/IMPROVEMENT_ANALYSIS.md)。
