# FORMAT.md — 输出契约、交付规范与语义复核自查表

本文档定义「科研多步骤数据分析」Skill 的四态 `output_contract` 100% 优先原则、防 Schema 键泄漏规范、默认回退 `result.json` 结构、最小调用样例（明确标注为示例）、`status` 四态判定表及 6 项语义复核自查表。

---

## 一、四态 `output_contract` 100% 优先与防 Schema 键泄漏规范

构建 `/app/output/result.json` 前，以原始任务契约为准，inspect 只提供摘要：

1. **四态契约解析规则（`mode`）**：
   - `json_schema`：展开业务必填键（支持 `required`、`properties`、`allOf` 浅层合并与 `$defs`）；若无 `required` 或为空，则属性默认可选。审计只检查常用类型、局部引用、枚举、必填项及额外属性限制，不支持完整 JSON Schema。
   - `field_list`：将字符串列表直接作为 `result.json` 顶层必填键名。
   - `kv_dict`：提取非元关键字的业务键名及其期望类型或路径约定。
   - `default_fallback`：未声明契约时，回退使用第二节默认结构（保留 `case_id`、`status`、`sources`、`uncertainty`、`change_records`，按任务补充检查点摘要和产物键）。
2. **严禁 Schema 元关键字泄漏**：严禁将 `$schema`、`$id`、`$defs`、`definitions`、`properties`、`required`、`allOf`、`anyOf`、`oneOf`、`items`、`additionalProperties` 等元关键字写入 `result.json`。
3. **100% 命名与结构优先**：`output_contract`（及 `task.md` 明确约定）的键名、层级或内嵌对象拥有 **100% 优先级**（例如 `stats_json`、`report_md`、`figures`、`script_path` 或内嵌统计字典）；**仅在未定制结构时回退第二节默认格式**。
4. **严格路径解析与防误判规则**：
   - 相对路径严格从 `result.json` 父目录解析，必须包含实际子目录，禁止跨目录寻找同名文件；标量 `0` 与 `False` 均属合法非空值。
   - 路径类键或含已知文件后缀的值会检查磁盘存在性，单位字符串（如 `"pg/mL"`）、URL（`https://...`）及自然语言 `summary`/`results` 不按文件存在性误杀；无变更时 `change_records: []` 合法。
   - `pipeline_kit.py audit` 为**严格只读校验**，绝不自动修改 `result.json`，且任何降级态严禁清空磁盘已有合法产物。

---

## 二、默认回退 `result.json` 结构（无定制契约时适用）

当 `output_contract.mode == "default_fallback"` 时，推荐采用以下清晰结构：

- `case_id`：与 `/input/case.json` 完全一致；
- `status`：`"success" | "partial" | "needs_review" | "failed"`；
- `sources`：全部原始输入文件及 `sha256` 摘要列表；
- `change_records`：逐条透明记录清洗、去重、过滤、单位换算与类型转换（建议含 `step`、`action`、`target`、`rule`、`affected_rows`、`reason`；若输入完全洁净无修改，允许空列表 `[]`）；
- `pipeline_checkpoints`：与 `<work>/checkpoints.json` 同步的五段检查点摘要（含 `stage`、`name`、`status`、`n_in`、`n_out`、`artifacts`、`rollback_to`、`note`）；
- `cleaned_data` / `statistical_results` / `figures` / `analysis_report` / `reproducible_script`：各阶段真实落盘产物路径（或按契约要求内嵌对象）；
- `uncertainty`（列表）与 `limits`（列表）：非 `"success"` 时至少一项非空，诚实披露数据缺项、字体回退、共线性或阶段回退诊断。

---

## 三、最小调用样例与示意输出（示例）

> **【示例声明，非真实赛题或官方评测结果】**：以下内容仅为最小调用命令与脱敏 `result.json` 示意输出，用于展示字段口径与检查点回退记录；实际任务若定义 `output_contract`，必须 100% 服从契约键名。

### 1. 最小端到端 CLI 调用示例
```bash
# Step 1: 探底数据、SQLite 多表/亲和性、output_contract 与运行环境
python3 -B /skills/weekly-skill/scripts/pipeline_kit.py inspect --input /input --work /app/work --out /app/work/inspect.json

# Step 3: 运行原生五段分析脚本（按需导入 scripts/stat_methods.py）并逐段登记检查点
python3 -B /app/output/run_pipeline.py --input /input --work /app/work --output /app/output
python3 -B /skills/weekly-skill/scripts/pipeline_kit.py checkpoint --work /app/work --stage 1 --name ingest_align --status completed --artifacts /app/work/aligned.csv --n-in 120 --n-out 120
python3 -B /skills/weekly-skill/scripts/pipeline_kit.py checkpoint --work /app/work --stage 2 --name clean_qc --status completed --artifacts /app/output/cleaned_data.csv --n-in 120 --n-out 118 --note "filter: removed 2 confirmed duplicate records"

# 若 Stage 3 假设校验触发方法回退重算，先登记 rolled_back 指针再执行修正段：
python3 -B /skills/weekly-skill/scripts/pipeline_kit.py checkpoint --work /app/work --stage 3 --name stat_model --status rolled_back --rollback-to 3 --note "Shapiro p<0.01; fallback to Kruskal-Wallis + Dunn-Holm"
python3 -B /skills/weekly-skill/scripts/pipeline_kit.py checkpoint --work /app/work --stage 3 --name stat_model --status completed --artifacts /app/output/statistical_results.json --n-in 118 --n-out 118

# Step 4: 只读 10 项分级硬审计（不改写 result.json）
python3 -B /skills/weekly-skill/scripts/pipeline_kit.py audit --input /input --output /app/output --work /app/work --report /app/work/audit_report.json
```

### 2. 最小合法 `result.json` 示意输出（示例）
```json
{
  "case_id": "demo-multistep-01",
  "status": "success",
  "sources": ["measurements.csv (sha256: 9f8e7d6c...)"],
  "change_records": [
    {
      "step": "stage2_clean",
      "action": "parse_sentinel_to_null",
      "target": "measurements.value_mg_l",
      "rule": "sentinel_to_NA_no_zero_imputation",
      "affected_rows": 3,
      "reason": "converted 'ND' and '-999' to missing without zero fill"
    }
  ],
  "pipeline_checkpoints": [
    {"stage": 1, "name": "ingest_align", "status": "completed", "n_in": 120, "n_out": 120},
    {"stage": 2, "name": "clean_qc", "status": "completed", "n_in": 120, "n_out": 118, "note": "filter: confirmed duplicates"},
    {"stage": 3, "name": "stat_model", "status": "completed", "n_in": 118, "n_out": 118},
    {"stage": 4, "name": "visualization", "status": "completed", "n_in": 118, "n_out": 118},
    {"stage": 5, "name": "report_backfill", "status": "completed", "n_in": 118, "n_out": 118}
  ],
  "cleaned_data": "cleaned_data.csv",
  "statistical_results": "statistical_results.json",
  "figures": ["fig1_group_comparison.pdf", "fig1_group_comparison.png"],
  "analysis_report": "analysis_report.md",
  "reproducible_script": "run_pipeline.py",
  "uncertainty": ["Unit concentration reported in mg/L; 3 ND/-999 entries excluded from parametric mean."],
  "limits": []
}
```

---

## 四、`status` 四态判定规则

| `status` | 触发条件 | 必填要求 |
| :--- | :--- | :--- |
| `"success"` | `audit` 退出码 `0`、契约必填键完整、核心五段分析与产物真实落盘；源数据有客观缺项但已如实披露且主流程完整时仍标 `"success"` | `sources` 非空 |
| `"partial"` | 存在局部阻塞（如某列全空、部分组 `n<3`、无绘图库仅产出统计与报告、或 `audit` 修复达 2 轮仍余局部非核心缺项），但主体产物已落盘 | 非空 `limits` 或 `uncertainty` |
| `"needs_review"` | 存在输入致命歧义或损坏（`case.json` 损坏、关键数据表/SQLite 损坏、单位无法唯一换算或全列零方差）需人工裁决 | 非空 `limits` 或 `uncertainty` |
| `"failed"` | 仅在完全无法产生任何有效分析结论或运行环境遭遇不可恢复致命故障时使用，仍须保留已落盘诊断与检查点 | 非空 `limits` 与 `uncertainty` |

---

## 五、6 项语义复核自查表（`audit` 退出码 `0` 后逐条确认）

| 序号 | 复核维度 | 通过标准 |
| :---: | :--- | :--- |
| 1 | 契约与零污染 | 100% 匹配 `output_contract` 必填键，零 `$schema`/`properties`/`required`/`$defs`/`allOf` 泄漏 |
| 2 | 样本守恒与留痕 | `n_in -> n_out`、`change_records`、`checkpoints.json` 与报告样本量自洽，未将哨兵填 `0` 或擅自插补 |
| 3 | 统计前提与校正 | 需要推断时按所选方法核对适用前提，禁 ≥3 组错套未校正 t 检验，主检验绑效应量、95% CI 与多重校正 |
| 4 | 无视觉出图合规 | 图表（若有）用无界面方式渲染，Matplotlib 使用 `Agg` 后端、色盲安全配色、含物理单位/`n`/误差棒定义，且通过 `media_probe` 验活 |
| 5 | 报告数字同源回填 | `analysis_report.md` 关键统计量、p 值、效应量与样本量直接回填自统计 JSON，无记忆编造或因果夸大 |
| 6 | 可复跑与诚实降级 | `.py` 脚本固定 `seed=42`、非空壳且通过 `ast.parse`；非 `"success"` 态已如实披露 `limits` 与 `uncertainty` |
