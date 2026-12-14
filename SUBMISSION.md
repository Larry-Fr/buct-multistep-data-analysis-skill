# 科研多步骤数据分析 — 参赛 Skill 说明

## 一、好任务（解决什么真实问题）

- **科研多步骤分析痛点**：真实科研数据分析绝非单一孤立环节，而是涵盖“异构数据导入与字段单位对齐 → 缺失哨兵与异常清洗 → 先验假设检验与回归建模 → 发表级可视化出图 → 报告生成与数字同源回填”的五段长链路任务。原始输入常夹杂编码/注释行错位、SQLite 多表与 `TEXT` 亲和性混合单位、自增主键掩盖重复观测、`ND`/`<LOD`/`-999` 哨兵、跨量纲特征及小样本退化等复合陷阱，任一环节断裂或口径漂移都会导致整条结论失真。
- **无 Skill 基线常见失效模式**：① 跳过编码与多表探底，把缺失哨兵补 `0` 或调用内置数据集替代真实输入；② 未检正态性/方差齐性/共线性（VIF），对 `≥3` 组直接套用未校正两样本 t 检验或遗漏效应量与 95% CI；③ 中间步骤缺乏检查点与失败回退机制，遇假设违背或局部异常时要么静默忽略、要么推倒清空前序合法产物；④ 报告文字凭记忆手写数值导致与统计 JSON 不一致，或将 JSON Schema 元关键字泄漏至 `result.json`。
- **交付目标**：打造**零私有 DSL 轻外骨骼**多步骤分析 Skill，在纯标准库零强依赖条件下贯通五段科研分析，提供追加式轻量检查点与失败回退账本、四态契约 100% 优先适配及 10 项只读确定性硬审计，确保全链路可复跑、数字同源且遇阻塞诚实降级。

---

## 二、好作品（方案、流程、生态复用与适用边界）

### 1. 零 DSL 轻外骨骼架构与创新机制
摒弃易引发预算失控与解析脆性的私有工作流 DAG DSL，采用 **“1 个纯标准库 CLI 入口（`pipeline_kit.py`：`inspect` / `checkpoint` / 只读 `audit`） + 3 个正交底层模块（`data_probe.py` / `media_probe.py` / 可选 `stat_methods.py`）”** 四步三段式流水线：
1. **全域探底（`pipeline_kit.py inspect`）**：纯标准库探测四态 `output_contract`（`json_schema` 含 `$defs`/`allOf`、`field_list`、`kv_dict`、`default_fallback`）、多编码/注释行/错列行、SQLite 多表与 `TEXT` 亲和性混合单位、非 ID 重复行、哨兵分布、零方差/`n<3` 风险及脱敏后的运行环境资源。
2. **轻量步骤检查点与失败回退（`pipeline_kit.py checkpoint`）**：以追加式 `<work>/checkpoints.json` 追踪 Stage 1–5 产物 `sha256`、文件大小与 `n_in -> n_out` 样本变化；遇前提违背或局部失败时登记 `--status rolled_back --rollback-to <stage>` 或 `degraded` 指针并保留诊断，**绝不删除前序合法产物**。
3. **原生五段计算与可选原语（`stat_methods.py`）**：允许模型直接编写原生 Python 串联清洗、统计、出图与报告同源回填，并按需导入纯标准库+SciPy 自动加速的 `stat_methods.py`（描述统计、正态/齐性检验、参数/非参数两组及多组比较、双层校正、OLS+VIF 与相关性）。
4. **10 项只读分级硬审计（`pipeline_kit.py audit`）**：严格只读不改写 `result.json`，覆盖契约防泄漏、`status` 合法性、严格路径存在性（防 `pg/mL` 与 URL 误判）、`sources`/`change_records`、检查点与样本守恒、`.py` `ast.parse` 非空壳校验、`media_probe.py` 无视觉像素/尾标验活及报告数字同源软抽检。

### 2. 提交包结构与运行边界
- **纯净交付骨架（8 个 UTF-8 纯文本文件，约 `121.9 KB`，远低于 `2 MB` 上限）**：`SKILL.md`（58 行）、`FORMAT.md`（116 行）、`references/pipeline_rules.md`（49 行）、4 个纯标准库脚本（`scripts/pipeline_kit.py` 380 行、`scripts/data_probe.py` 371 行、`scripts/media_probe.py` 332 行、`scripts/stat_methods.py` 378 行，全部 `≤ 385` 行且零 `__pycache__`）、`SUBMISSION.md` 及待推送公开仓库的 `GITHUB_URL.txt`。
- **依赖与适用边界**：`Python 3.11+` 纯标准库即可完成全部探底、统计原语、检查点与审计；检测到 `scipy`/`matplotlib` 时自动加速计算与 `Agg` 后端发表级出图。适用于 CSV/TSV/JSON/SQLite 科研多步骤数据分析；**不适用**于实验方案设计、无随机化前提下的因果推断及整篇论文代写。
- **最小调用示例**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/pipeline_kit.py inspect --input /input --work /app/work --out /app/work/inspect.json
  python3 -B /skills/weekly-skill/scripts/pipeline_kit.py checkpoint --work /app/work --stage 1 --name ingest_align --status completed --artifacts /app/work/aligned.csv --n-in 120 --n-out 120
  python3 -B /skills/weekly-skill/scripts/pipeline_kit.py audit --input /input --output /app/output --work /app/work --report /app/work/audit_report.json
  ```

---

## 三、好效果（本地验证与 A/B 对照实测）

> **客观验证边界声明**：本节全部数据均为**本地自建 4 组脱敏基准案例（`tests/`）的自动化单测、子进程独立复跑与无 Skill 基线对照实测结果**，非官方隐藏评测集得分。

### 1. 自动化单测与提交包合规体检
- **自动化单元测试（`tests/test_pipeline_kit.py`）**：**`14 / 14` 全通过**（`OK`，耗时 `6.013s`），覆盖 `data_probe`（`resources.yaml` 凭证脱敏、四态契约、SQLite 多表/亲和性/非 ID 去重、损坏库容错）、`media_probe`（PNG 逆滤波/空白拦截/DPI、PDF `%%EOF`、SVG XML/越界）、`stat_methods`（`1e-100`/`1e100` 极端尺度与奇异共线降级）及 `pipeline_kit.py`（`inspect`/`checkpoint`/`rolled_back` 与只读 `audit` 10 项正负向校验）。
- **官方合规体检（`check_submission.py submission`）**：**`0 FAIL / 1 WARN`**（仅预期中待补 `GITHUB_URL.txt`）；`8 / 50` 文件，`121.9 KB / 2048 KB`；`SKILL.md` `58` 行；4 个脚本均 `≤ 385` 行且全部通过 `ast.parse`，零 `__pycache__`。

### 2. 本地 4 案例端到端 A/B 对照与子进程复跑（`tests/eval_compare.py`，耗时 `6.399s`）
采用 6 项任务中立科研指标（契约合规、数据洁净、统计严谨、媒体有效、报告数字同源、诚实降级，不用 Skill 专属字段扣基线分）：总分由无 Skill 基线 **`10 / 24`（`41.7%`）** 提升至加载本 Skill **`24 / 24`（`100.0%`）**，净增益 **`+58.3` 个百分点**；隔离目录子进程二次复跑数值一致性（`rel_tol=1e-12`）达 **`3 / 3`（100%）**，全部 4 案例 `pipeline_kit.py audit` 均为 `rc=0`（0 ERROR / 0 WARN）。

| 本地基准案例 | 核心挑战场景 | 无 Skill 基线 | 加载本 Skill | 复跑与审计实测 |
| :--- | :--- | :---: | :---: | :--- |
| `case_concrete_pipeline` | 单位混杂、哨兵 `ND`/`-999`、`$defs` Schema 契约 | `1 / 6` | **`6 / 6`** | `audit rc=0`；子进程复跑 `rel_tol=1e-12` 一致 |
| `case_iris_wine_sqlite` | 多表 SQLite、`TEXT` 混合单位、非 ID 去重、多重校正 | `1 / 6` | **`6 / 6`** | `audit rc=0`；子进程复跑 `rel_tol=1e-12` 一致 |
| `case_degraded_corrupt` | 损坏 JSON / `n<3` / 零方差触发回退与诚实降级 | `3 / 6` | **`6 / 6`** | `audit rc=0`；`rolled_back -> stage 2`，诚实 `needs_review` |
| `case_kv_contract` | 异构 `kv_dict`、空 `change_records: []`、`pg/mL` 防误判 | `5 / 6` | **`6 / 6`** | `audit rc=0`；子进程复跑 `rel_tol=1e-12` 一致 |
| **汇总（4 案例 × 6 指标）** | **五段流水线 + 检查点回退 + 异构契约全覆盖** | **`10 / 24 (41.7%)`** | **`24 / 24 (100.0%)`** | **净增益 `+58.3%`；可复跑案例 `3 / 3` 全一致** |
