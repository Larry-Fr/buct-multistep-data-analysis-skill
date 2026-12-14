---
name: scientific-multistep-analysis
description: 科研多步骤数据分析 Skill（Multistep Scientific Data Analysis）。适用于 CSV/TSV/JSON/SQLite 科研数据集的五段端到端分析：数据导入与字段单位对齐、缺失哨兵与异常清洗治理、先验假设检验与统计推断（含 OLS/VIF 与双层多重校正）、发表级无视觉出图、报告生成与数字同源回填，支持轻量步骤检查点与失败回退。触发词：多步骤数据分析、科研数据分析流水线、检查点与回退、假设检验与回归、科研出图、报告生成、multistep scientific data analysis、pipeline checkpoint、reproducible analysis。
---

# 科研多步骤数据分析（Multistep Scientific Data Analysis）

## 一、核心防错红线

1. **严禁伪造数据或套用内置样本**：必须现场读取 `/input/` 真实表或 SQLite 并记录 `input_sha256`；严禁调用 `sklearn`/`seaborn` 内置数据集（如 `bezdekIris`）；严禁将 `NA`/`-999`/`ND`/`<LOD`/空串补 `0` 或擅自插补，汇总表严禁反推总体参数。
2. **零私有编排 DSL，轻量检查点保真**：禁止强迫编写私有 DAG/YAML/JSON 工作流配置；直接使用原生 Python 模块化脚本贯通五段分析，通过 `pipeline_kit.py checkpoint` 维护追加式 `<work>/checkpoints.json` 账本，失败回退仅标注 `--status rolled_back --rollback-to <stage>`，严禁删除前序合法产物。
3. **契约 100% 优先且零 Schema 污染**：`output_contract` 键名与结构拥有 100% 优先级（`FORMAT.md` 默认结构仅作回退）；严禁将 `$schema`/`properties`/`required`/`$defs`/`allOf` 写入 `result.json`；`audit` 严格只读，绝不自动改写 `result.json`。
4. **纯文本无视觉铁律与诚实降级**：严禁声称“肉眼检查了图片”，图件有效性以 `pipeline_kit.py audit` 确定性探针为准；`audit` 硬 `[ERROR]` 局部修复上限 `2` 轮，遇真阻塞按 `FORMAT.md` 诚实置 `"partial"`/`"needs_review"`/`"failed"` 并写明 `limits` 与 `uncertainty`。

## 二、动态路径与状态对照

| 项 | 容器默认约定（支持本地回退） | 关键要求 |
| :--- | :--- | :--- |
| Skill 根目录 | `/skills/weekly-skill`（回退相对路径 `scripts/`） | 含 `SKILL.md`、`FORMAT.md`、`references/pipeline_rules.md` |
| 唯一 CLI 入口 | `scripts/pipeline_kit.py`（纯标准库） | 仅含 `inspect` / `checkpoint` / 只读 `audit` 三子命令 |
| 可选统计原语 | `scripts/stat_methods.py`（按需导入） | 纯标准库+SciPy 加速原语，非强制 DSL |
| 输入与工作区 | `/input`（含 `case.json`/`task.md`）→ `/app/work` | 动态发现数据表、SQLite 多表与环境资源，禁改输入 |
| 最终交付目录 | `/app/output/result.json` 及契约声明产物 | 相对路径相对 `result.json` 父目录解析；标量 `0`/`False` 有效 |
| `status` 四态 | `"success"` / `"partial"` / `"needs_review"` / `"failed"` | 非 `"success"` 必填非空 `limits` 或 `uncertainty` |

## 三、四步三段式确定性流水线

### Step 1：全域探底与风险画像（`inspect`）
- **01 交付要求**：优先运行容器路径命令（本地无挂载时回退 `scripts/pipeline_kit.py`）：
  ```bash
  python3 -B /skills/weekly-skill/scripts/pipeline_kit.py inspect --input /input --work /app/work --out /app/work/inspect.json
  ```
  解析 `case_id`、四态 `output_contract`、编码/分隔符/前置 `#` 注释/错列行、SQLite 多表与 `TEXT` 亲和性混合单位、非 ID 重复行、哨兵统计、零方差、`n<3` 及可用科学库。
- **02 事实边界**：未探底前严禁假设编码、分隔符、表名、单位或可用第三方库；严禁修改 `/input` 任何文件。
- **03 异常处理**：若 `case.json` 损坏（`case_parse_error`）或全部输入损坏/缺失，立即停止编造数据，按 `FORMAT.md` 置 `"needs_review"` 落盘并写明 `uncertainty`。

### Step 2：契约锁定与五段分析编排对齐
- **01 交付要求**：读取同目录 `FORMAT.md` 与 `references/pipeline_rules.md`，100% 锁定 `output_contract` 必填键与结构，规划五段执行流：①导入对齐 → ②清洗治理 → ③统计建模 → ④无视觉出图 → ⑤报告同源回填。
- **02 事实边界**：严禁将 JSON Schema 元关键字写入 `result.json`；未读清 `task.md` 前禁盲删 Concrete 重复配比行，Wine 等跨 `>1000×` 量纲特征须标准化或分面。
- **03 异常处理**：遇单位歧义、缺失字典、共线性（`VIF>=10`）或 `n<3` 小样本组，按 `pipeline_rules.md` 切换非参数/原始点图或降级标注，绝不硬凑参数检验。

### Step 3：原生五段执行、检查点登记与失败回退（`checkpoint`）
- **01 交付要求**：编写干净可复跑原生 Python 脚本（固定 `seed=42`，按需导入 `scripts/stat_methods.py`；有图件需求且 `matplotlib` 可用时设 `matplotlib.use("Agg")`、输出矢量 PDF/SVG + `>=300 dpi` PNG），每完成一段运行检查点登记：
  ```bash
  python3 -B /skills/weekly-skill/scripts/pipeline_kit.py checkpoint --work /app/work --stage <1..5> --name <stage_name> --status completed --artifacts <p1,p2> --n-in <N1> --n-out <N2>
  ```
  按 `output_contract` 写出 `/app/output/result.json`（含 `sources`、`change_records`、`pipeline_checkpoints`），确保报告数字严格从统计 JSON 同源回填。
- **02 事实边界**：`n_in -> n_out` 样本变化须守恒（`join`/`merge`/`filter` 须在 `--note` 与 `change_records` 显式声明）；严禁写仅 `print` 占位的空壳 `.py` 脚本。
- **03 异常处理**：某阶段失败或假设违背需重跑时，执行 `checkpoint --stage <k> --name <name> --status rolled_back --rollback-to <m> --note "<原因>"`（或 `--status degraded`）保留诊断并回退重算，绝不删除前序合法产物。

### Step 4：只读硬审计与科学语义复核（`audit`）
- **01 交付要求**：运行只读 10 项分级审计命令（校验契约、样本守恒、检查点、`ast.parse`、媒体像素/尾标及报告数值同源抽检）：
  ```bash
  python3 -B /skills/weekly-skill/scripts/pipeline_kit.py audit --input /input --output /app/output --work /app/work --report /app/work/audit_report.json
  ```
  退出码为 `0` 后，逐条完成 `FORMAT.md` 第五节的 **6 项语义复核自查表**即可交付。
- **02 事实边界**：`audit` 严禁改写 `result.json`；存在 `[ERROR]` 时严禁标 `"success"`；仅 `[WARN]`（`rc=0`）时勿陷入无意义返工。
- **03 异常处理**：退出码 `1` 时仅针对 `[ERROR]` 局部修补并重跑 `audit`（上限 `2` 轮）；仍受客观阻塞时保留已有合法产物，诚实置 `"partial"`/`"needs_review"`/`"failed"` 并写明 `limits` 与 `uncertainty`。
