---
name: scientific-multistep-analysis
description: 科研多步骤数据分析。处理 CSV、TSV、JSON 和 SQLite，完成字段与单位对齐、清洗留痕、分组与配对统计、可视化及报告回填，交付可复算代码和失败恢复证据。Reproducible scientific analysis, plots and reports.
---

# 从原始记录到可复算报告

## 读题和取数
读 /input/task.md、case.json、字典及实际材料。先确定独立观测单位、分析范围、主估计的方向和单位、必交文件与 output_contract。禁止用内置同名数据替代。原始输入只读。
容器用以下命令。其他环境按实际位置替换路径。Python 3.11+，标准库可运行。
```bash
KIT=/skills/weekly-skill/scripts/pipeline_kit.py
python3 -B "$KIT" inspect --input /input --work /app/work --out /app/work/inspect.json --portable /app/output
```
完整字段、表名、编码和风险在 inspect.json。抽样只供定位，核对全量主表。--portable 复制三个可随成品重跑的模块，遇同名改动会停下。简单查询或不允许额外文件时省略此参数，用原生脚本。

## 只写本题需要的分析
把入口脚本放进输出目录。用 Python 处理本题的清洗、字段映射和科学解释。不要重写下列已有功能或另建工作流。
- 按原始键或行号保留原值、终值、规则、排除理由和前后计数。标明真零、缺失、检出限和不可换算值。相同测量不等于重复样本。
- 多表先查两侧键、版本和未匹配记录，再核对连接前后行数。SQLite 用只读连接，保留实际 SQL，勿叠加主表、视图和字典。配对按 ID 对齐，再按指定方向相减。
- 分组描述可直接用以下示例。替换字段和处理规则，按题意选估计量、图和键名。rows 是已清洗的字典列表，每行一个分析单位。
```python
from study import Study
with Study(__file__) as s:  # 自动定位同级 input/ 或 /input，可传 src= 和 work=
    raw = s.csv("measurements.csv")  # 字符串 ID，自动识别 TSV，支持 delimiter= 和 encoding=
    rows = [r for r in raw if r["reading"] != "ND"]
    excluded = [r["sample"] for r in raw if r["reading"] == "ND"]
    g = s.grouped(rows, by="arm", value="reading", key="sample", unit="mg/L",
                  n_in=len(raw), rule="filter: ND", title="Concentration")
    text = f"# Concentration\n\n{s.table}\n\nND excluded: {len(excluded)}. Descriptive only."
    s.finish(dict(groups=g, change_records=[dict(rule="ND", ids=excluded)],
                  uncertainty=["No causal inference"]), text)
```
- grouped 写 clean.csv、groups.csv 和均值 ± 样本 SD 的 means.svg，可用 clean=、table=、figure= 改名。传 figure=None 禁用图。仅在键应唯一时传 key。分组键为字符串，值含 n、mean、sd、median、q1、q3、min、max、iqr、outliers。组内 1.5 IQR 只标记。空组、非有限值和未解析单位须先处理。
- s.values 是各组数列。需要秩检验时用 from study import kruskal，kruskal(s.values) 返回 h、df、p、epsilon_squared。其他推断见 references/pipeline_rules.md。按设计说明假设、效应大小和不确定性，不因检验显著而宣称因果。
- s.write_csv(name, rows) 写非空明细。s.finish(result, text, report="report.md", extras=[]) 写报告和 result.json，登记附加文件名。默认补 case_id、status、sources、script_path、report_path 及已有 clean_path、figure_path。封闭契约传 exact=True 并给完整对象。原键名、层级和状态枚举优先，路径相对 result.json。保留 uncertainty、change_records。例子与自定义流水线见 FORMAT.md。

## 运行和交付
先保存可用的部分结果，实际执行脚本。报告、表和图取自同一计算对象。回原始记录独立复核主数字、分母、单位、对照方向和图中误差含义，检查脚本脱离工作目录能否复跑。
```bash
python3 -B /app/output/run.py
python3 -B "$KIT" audit --input /input --output /app/output --work /app/work --report /app/work/audit_report.json
```
Study 已自动登记阶段，无需重复登记。交付后可运行 python3 -B /app/output/study.py /input 查出最早过期阶段。修正原因并重算受影响的下游。审计只查一致性，不能证明科学结论。
errors 最多修复两轮，warnings 只复核。材料缺失、无法判断、执行失败分开写明。保留已生成的有效文件，无法运行时标明未执行项。契约未指定时用 success、partial、needs_review 或 failed，未完成要写明影响和限制。
