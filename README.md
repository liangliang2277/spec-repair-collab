# Spec-Repair-Collab: 基于 OpenCollab 的规格驱动多智能体代码修复与对抗评审研究

本项目基于 [RISE-X-Lab/OpenCollab](https://github.com/RISE-X-Lab/OpenCollab)（`v0.9.6`）构建，面向软件工程多缺陷与跨模块代码修复场景，自主设计了**严格只读隔离 + 动态对抗探针的多智能体修复工作流（`spec-repair`）**，并在 **13 个评测任务 × 3 次独立重复运行（累计 135+ 次真实 `deepseek-chat` 实验）** 上系统评估了效果、耗时、Token 成本、**协作依从度（Adherence）**、多智能体失效模式消融，以及对 OpenCollab 内置 **Weave 工作流缺陷的定位、改进与前后验证**。

---

## 1. 多智能体分工与协作架构

借鉴 OpenCollab 论文关于 **“协作幻觉（Illusion of Collaboration）”** 的核心发现——当主导/评审智能体拥有写文件权限时，极易越界直接改代码使团队退化为单智能体——本项目在 **工具集构造层** 与 **Python 确定性控制流层** 强制执行权限与职责分离，并通过自定义只读工具 `python_probe` 解决纯静态代码审查的盲区：

```mermaid
flowchart LR
    Repo["Buggy Repo + Issue/Spec"] --> V0["Verifier (Deterministic)<br/>pytest -rap initial check"]
    V0 --> D["Diagnoser (READ-ONLY)<br/>file_read / grep / git_diff<br/>-> DIAGNOSIS_SCHEMA"]
    D --> C["Coder (READ+WRITE+BASH)<br/>file_write / apply_patch / bash"]
    C --> V1["Verifier (Deterministic)<br/>pytest -rap check"]
    V1 --> R["Adversarial Reviewer (READ-ONLY + PROBE)<br/>file_read / grep / git_diff / python_probe<br/>-> REVIEW_SCHEMA"]
    R -- "verifier_ok && APPROVE" --> Done["Verified Delivery"]
    R -- "Failed or REQUEST_CHANGES<br/>(round < max_repair_rounds)" --> Rep["Repair Coder (Fresh Session)<br/>bounded budget & steps"]
    Rep --> V1
```

### 角色职责与权限隔离设计
| 角色 | 授予工具 | 权限边界 | 交接契约 |
| --- | --- | --- | --- |
| **Diagnoser** | `file_read`, `grep`, `git_diff` | **严格只读** | `DIAGNOSIS_SCHEMA`（全部根因、目标文件、修复步骤、隐藏边界清单） |
| **Coder** | `file_read`, `file_write`, `apply_patch`, `grep`, `git_diff`, `bash` | 读写 + 测试 | 阅读源码与设计文档，实现最小通用修复并运行可见测试 |
| **Verifier** | `evidence_tools("bash")` + `with_pass_reporting` | 确定性执行（零幻觉） | 解析真实 pytest 退出码与通过证据 |
| **Adversarial Reviewer** | `file_read`, `grep`, `git_diff`, **`python_probe`（自定义只读探针）** | **严格只读（禁止写文件/起子进程）** | 动态构造对抗输入探测边界漏洞，输出 `REVIEW_SCHEMA`（`APPROVE` / `REQUEST_CHANGES`） |
| **Repair Coder** | 同 Coder（独立新鲜会话，受控子预算） | 有界迭代修复 | 针对失败测试与 Reviewer 探针反例执行靶向修复 |

> 仓库同时提供等价的只读隔离 Cooperative Team 配置 [`team.yaml`](team.yaml)（可通过 `opencollab team show --team-config team.yaml` 验证拓扑与权限）。

---

## 2. 目录结构

```text
spec-repair-collab/
├── workflows/spec_repair.py           # @workflow("spec-repair") 核心工作流 + 自定义只读工具 python_probe
├── team.yaml                          # 等价只读隔离的 OpenCollab Team YAML 配置
├── src/spec_repair_collab/
│   ├── schemas.py                     # Diagnoser / Reviewer 结构化 JSON Schema 契约
│   ├── prompts.py                     # 各角色系统提示词模板
│   ├── metrics.py                     # Token 成本估算器 + OpenCollab JSONL Trace Adherence 审计器
│   └── benchmarks.py                  # 基准任务加载、独立 Git 沙箱物化、Visible + Held-out 双套评测
├── benchmarks/                        # 13 个 Python 修复基准任务（涵盖单模块、多文件架构、症状型 Issue 与安全加固）
│   ├── 01_interval_scheduler/ .. 06_dep_resolver/              # 6 个单模块多缺陷算法/系统组件任务
│   ├── 07_multi_file_billing_ledger/ .. 08_multi_file_workflow_dag/  # 2 个跨文件复杂业务/调度不变量任务
│   ├── 09_symptom_auth_session/ .. 11_symptom_config_loader/   # 3 个 GitHub 症状型 Issue（不变量隐含于仓库文档）
│   └── 12_url_ssrf_validator/ .. 13_csv_formula_exporter/      # 2 个低规格提示安全边界加固任务（SSRF / CSV 注入）
├── scripts/
│   ├── run_eval.py                    # 统一并发评测驱动（支持 simple_oneshot / single / spec_repair / weave 与 --repeats）
│   ├── analyze_results.py             # 自动汇总均值±标准差 Markdown 报告
│   ├── merge_and_summarize.py         # 实验批次整合与消融统计脚本
│   ├── repro_weave_issue.py           # 零 API 确定性复现 OpenCollab Weave 框架缺陷脚本
│   └── live_weave_before_after.py     # 真实 LLM 在线验证 Weave 改进前后效果脚本
├── docs/
│   ├── ISSUE_DRAFT.md                 # 提交至 RISE-X-Lab/OpenCollab 的完整 Issue 报告
│   └── IMPROVEMENT_ANALYSIS.md        # Weave 框架改进前后对比与收益/不足深度分析
├── tests/                             # 离线单元测试与 Mock LLM 端到端回归测试
└── results/                           # 全部真实实验原始 JSON 数据与统计汇总表
```

---

## 3. 运行方法

> **环境要求**：OpenCollab 本地文件适配器依赖 Linux/macOS POSIX 原语（`fcntl.flock`、`O_NOFOLLOW`、`renameat2`）。Windows 下请在 **WSL2 (Ubuntu)** 中运行。

### 3.1 安装与工作流发现校验
```bash
# 1. 在 OpenCollab 仓库安装依赖（Python >= 3.10）
cd /path/to/OpenCollab
uv sync --locked --extra dev

# 2. 进入本项目校验工作流发现、Team 拓扑与离线测试集
cd /path/to/spec-repair-collab
PYTHONPATH=src OPENCOLLAB_WORKFLOWS_DIR=workflows opencollab workflow list --workspace .
opencollab team show --team-config team.yaml
pytest -v
```

### 3.2 运行真实 LLM 对比实验
在 `OpenCollab/configs/.env` 中配置模型（本项目实验使用 `deepseek-chat`，`temperature=0.2`）：
```bash
OPENCOLLAB_CONFIG_FILE=/path/to/OpenCollab/configs/.env \
PYTHONPATH=src python scripts/run_eval.py \
  --modes simple_oneshot single spec_repair \
  --repeats 3 \
  --budget 220000 \
  --concurrency 4 \
  --output results/eval_results.json

python scripts/analyze_results.py results/eval_results.json --out results/eval_summary.md
```

### 3.3 复现 OpenCollab Weave 框架缺陷与验证改进
```bash
# 1. 零 API 确定性复现（涵盖单调递增修复、真停滞、修A破B震荡 3 种场景）
python scripts/repro_weave_issue.py --json-out results/weave_repro_after.json

# 2. 真实 DeepSeek 在线多轮修复前后对照（3 次重复）
OPENCOLLAB_CONFIG_FILE=/path/to/OpenCollab/configs/.env \
python scripts/live_weave_before_after.py --repeats 3
```

---

## 4. 实验验证结果与深度分析

所有实验统一固定模型为 **`deepseek-chat`**（`OPENCOLLAB_TEMPERATURE=0.2`），每个任务均由**可见测试（`tests/test_visible.py`）**与**隐藏测试（`heldout/test_heldout.py`，运行期间对智能体完全不可见）**双重评判，每个配置在全部 **13 个任务上独立重复运行 3 次**。

### 4.1 主实验：三层基线与多智能体整体对比（13 Tasks × 3 Repeats = 117 Runs）

- **`simple_oneshot`（简单单轮基线）**：仅授予文件读写与搜索工具（无 `bash` 反复自测循环，`max_steps=6`），衡量单次推理修补能力。
- **`single`（OpenCollab 内置 `Single2` 强单智能体基线）**：完整读写 + `bash` 测试循环（`max_steps=20`）。
- **`spec_repair`（本项目 `v2` 多智能体工作流）**：只读 `Diagnoser` + `Coder` + 确定性 `Verifier` + 带只读动态探针 `python_probe` 的 `Adversarial Reviewer` + 有界 `Repair`。

| Mode | Runs | Visible Pass | Held-out Pass | Avg Latency (s) | Avg Tokens | Avg Cost / Run (USD) | Total Cost (39 Runs) | Adherence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `simple_oneshot` (简单单轮基线) | 39 | 36/39 (92.3%) | **36/39 (92.3%)** | 13.24 ± 4.18 | 32,505 ± 8,138 | \$0.0155 | \$0.6053 | N/A |
| `single` (`Single2` 强单智能体基线) | 39 | 39/39 (100.0%) | **39/39 (100.0%)** | 13.73 ± 7.23 | 47,683 ± 30,418 | \$0.0228 | \$0.8880 | N/A |
| `spec_repair` (Ours, `v2`) | 39 | 39/39 (100.0%) | **39/39 (100.0%)** | 35.81 ± 8.79 | 110,636 ± 37,863 | \$0.0528 | \$2.0603 | **39/39 (100.0%)** |

> 完整逐任务明细见 [`results/eval_summary.md`](results/eval_summary.md) 与原始数据 [`results/eval_results.json`](results/eval_results.json)。在 `simple_oneshot` 失败的任务中，`03_expr_evaluator`（一元负号与右结合幂运算耦合优先级）3 次仅通过 1 次，`07_multi_file_billing_ledger`（跨文件分摊取整与多次部分退款精确到分不变量）3 次失败 1 次；引入可执行验证与多智能体审查后均稳定达到 `3/3`。

### 4.2 关键消融实验：多智能体为什么会“帮倒忙”？又如何被修复？（`spec_repair v1` vs `v2`）

在跨文件症状型任务（`10_symptom_order_book` 撮合引擎、`11_symptom_config_loader` 配置合并插值器）的早期实验中，我们观察到一个极有价值的反直觉现象：**初代多智能体 `spec_repair v1` 的隐藏测试通过率反而暴跌至 `33.3% (2/6)`，显著低于单智能体**！通过检查 OpenCollab `--trace` 轨迹，我们定位了两个典型的多智能体架构失效模式，并在 `v2` 中针对性解决：

1. **分阶段硬预算碎片化导致的 Coder 预算饥饿（Budget Starvation）**：`v1` 在 `140k` 总预算下给 `Coder` 分配 `0.55` 剩余硬上限（约 `59k` tokens），在多文件仓库中 `Coder` 尚未写完补丁便触及会话硬上限被强制截断；`v2` 调整为 `0.65` 动态配额并将复杂任务总池提升至 `220k`。
2. **有损摘要交接 + 纯静态评审盲区（Information Bottleneck & Static Review Blindness）**：`v1` 的 `Coder` 仅依赖 `Diagnoser` 压缩后的 JSON 摘要而未回读原始 `SPEC.md`/`DESIGN.md`，且 `Reviewer` 只能肉眼看 `git diff` 无法执行边界探测；`v2` 要求 `Coder` 直读规范文档，并基于 `opencollab.tools.Tool` 协议为只读 `Reviewer` 开发了严禁写文件的动态探针工具 **`python_probe`**。

| 多智能体版本（Tasks 10 & 11，各重复 3 次 = 6 Runs） | Visible Pass | Held-out Pass | Avg Latency (s) | Avg Tokens | Adherence |
| --- | ---: | ---: | ---: | ---: | ---: |
| `spec_repair v1`（刚性 0.55 子预算 + 有损摘要 + 纯静态 Reviewer） | 4/6 (66.7%) | **2/6 (33.3%)** | 33.75 | 100,682 | 6/6 (100%) |
| `spec_repair v2`（自适应 0.65 子预算 + 文档直读 + `python_probe` 动态探针） | **6/6 (100.0%)** | **6/6 (100.0%)** | 46.76 | 160,090 | **6/6 (100%)** |

### 4.3 独立思考：何时该用多智能体，何时 `Single2` 更优？
实验数据清晰揭示了多智能体协作的**成本-收益边界**：
- 相比无验证循环的 `simple_oneshot`（92.3%），`spec_repair v2` 消除了复杂优先级与跨文件金额守恒边界上的长尾失败（100%）。
- 但与 OpenCollab 内置强单智能体 `Single2`（同样 100%，平均仅需 `47.7k` tokens / `13.7s`）相比，`spec_repair v2` 付出了 **约 2.32 倍的 Token 成本与 2.61 倍的延迟**。这印证了 OpenCollab 论文的核心洞察：在中小规模、单会话上下文足以容纳且配备完整 `bash` 测试权限的任务上，强单智能体循环的性价比极高；多智能体流水线的核心不可替代价值在于**强制读写隔离治理（100% Adherence）、结构化根因与独立对抗审计留痕**，以及在超大上下文或高安全合规要求下防止单一会话“既当运动员又当裁判员”。

---

## 5. OpenCollab 框架问题反馈（Issue）

在源码审计与测试 OpenCollab `v0.9.6` 内置 `weave` 工作流（`opencollab/builtin_workflows/weave/`）时，发现了一个**导致多轮渐进式修复被提前误杀的框架缺陷**（经检索上游 Issues 确认无重复）：

- **根因定位**：
  1. `opencollab/builtin_workflows/weave/_execution.py` 在执行识别出的 pytest 检查命令时，已通过 `with_pass_reporting` 自动追加 `-rap`，使 pytest 在即使存在失败用例时也会打印每一个通过节点（`PASSED <nodeid>`）。
  2. 但 `opencollab/builtin_workflows/weave/__init__.py` 的 `WeaveAdapter.verify()` 在构造 `WeaveCheck.progress_markers` 时仅写了：
     `tuple(row["command"] for row in rows if row["ok"])`
  3. 这导致当用户按官方推荐传入单条 pytest 命令（如 `"python -m pytest tests/ -q"`）时，只要命令内还有 1 个测试未通过，`row["ok"]` 即为 `False`，`progress_markers` 恒为空元组 `()`。`WeaveAdapter.improved(before, after)` 在每一轮部分修复后均返回 `False`，触发默认 `stagnant_round_limit=2` 在第 2 轮结束后以 `rounds_without_observable_progress` **提前中止修复循环**，使 `max_repair_rounds=3`（或更高配置）形同虚设！
- **完整 Issue 提交文本与复现证据**：见 [`docs/ISSUE_DRAFT.md`](docs/ISSUE_DRAFT.md)。

---

## 6. 框架改进实践与前后对比（离线确定性 + 在线 DeepSeek 双重验证）

我们在本地 OpenCollab 仓库的独立分支 `fix/weave-pytest-node-progress` 上完成了修复，并额外解决了**“修 A 破 B / 修 B 破 A”震荡绕过停滞检测**的二阶隐患：

1. **提取 pytest 节点级进展标记**：在 `_verify_commands` 中（当命令正常执行、未超时且输出未截断时）从 `-rap` 输出提取唯一通过节点 `row["passed_nodes"]`，并在 `WeaveAdapter.verify()` 中生成 `f"{command}::{node}"` 粒度的 `progress_markers`。
2. **防震荡严格基数守卫**：在 `WeaveAdapter.improved(before, after)` 中要求 `bool(after_markers - before_markers) and len(after_markers) > len(before_markers)`，确保只有**净通过节点数严格增长**才重置停滞计数。
3. **上游工程质量门禁**：通过 OpenCollab 全部 78 项 `test_weave_execution.py` 测试（含新增 2 项回归测试）、`ruff check` 零警告、`lint-imports` 4/4 架构契约全部保持。

### 6.1 零 API 确定性三场景对照（`scripts/repro_weave_issue.py`）

| 测试场景 (`max_repair_rounds=3, stagnant_round_limit=2`) | 改进前 (`OpenCollab v0.9.6`) | 改进后 (`fix/weave-pytest-node-progress`) |
| --- | --- | --- |
| **1. 单调递增修复** (`1/4 -> 2/4 -> 3/4 -> 4/4`) | `delivery_ok=False`（第 2 轮误判停滞提前中止） | **`delivery_ok=True`**（识别每轮节点进展，第 3 轮全部通过） |
| **2. 真实停滞** (`1/4 -> 1/4 -> 1/4`) | `delivery_ok=False`（第 2 轮停滞中止，225 tokens） | `delivery_ok=False`（仍在第 2 轮停滞中止，225 tokens，无退化） |
| **3. 震荡回归** (`{add} -> {sub} -> {add}`) | `delivery_ok=False`（第 2 轮停滞中止，225 tokens） | `delivery_ok=False`（基数守卫成功拦截震荡，第 2 轮中止） |

### 6.2 真实 `deepseek-chat` 在线多轮渐进修复对照（4 模块增量修复 × 3 次重复，`scripts/live_weave_before_after.py`）

| 版本 | Repeats | `delivery_ok` 通过率 | 实际执行修复轮数 | 每轮 `observable_progress` | 平均耗时 (s) | 平均 Tokens |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| **改进前 (`v0.9.6`)** | 3 | **0/3 (0.0%)** | 2.0（全部提前中止） | `[False, False]` | 14.02 ± 1.57 | 28,226 ± 1,775 |
| **改进后 (`after_fix`)** | 3 | **3/3 (100.0%)** | **3.0（跑满完成交付）** | **`[True, True, True]`** | 19.87 ± 2.26 | 40,413 ± 3,057 |

详细收益与局限性分析（如 Go/Django runner 节点粒度扩展、Flaky 测试场景下的跨轮次高水位线优化方向）请参阅 [`docs/IMPROVEMENT_ANALYSIS.md`](docs/IMPROVEMENT_ANALYSIS.md)。
