# 交付格式与复跑

## 按案例定义输出

先读 case.json 原文和 task.md。inspect 只列摘要。不要把 Schema 定义抄进结果。

| output_contract 的形式 | 如何填写 |
|---|---|
| JSON Schema | 遵循 required、properties、枚举及嵌套层级。没有 required 时属性默认可选。审计支持常用类型、局部引用、allOf 和 additionalProperties=false。其他条件分支需逐项核实。 |
| 字符串列表 | 每个字符串是顶层键。 |
| 键值字典 | 用业务键名，按对应说明填写数值、对象或真实路径。 |
| 未给契约 | 用下方示例的通用键。按题意增加清洗表、统计对象、图、查询或代码。 |

文件路径从 result.json 所在目录算起，保留子目录。来源可用文件名、表、原始行或键、字段、版本及哈希。原始数据按授权保留。无法附原表时保留来源清单和精确取数方法。
明确列出规则、原值和终值、受影响数量及原因。无变更时 change_records 可为空数组。不要把零、false、缺失和未测混为一谈。

以下仅为结构示例，假设一组的两次有效观测为 2 和 4 mg/L。文件名代表实际运行时需生成的产物。

```json
{
  "case_id": "demo",
  "status": "success",
  "sources": [{"file": "measurements.csv", "rows": "2–3", "field": "reading"}],
  "change_records": [],
  "uncertainty": ["Descriptive only. The sampling design is unknown."],
  "estimate": 3.0,
  "unit": "mg/L",
  "clean_path": "clean.csv",
  "report_path": "report.md",
  "script_path": "run.py"
}
```

## 使用可移交的分析脚本

把 SKILL.md 示例保存为 output/run.py，用 SUBMISSION.md 的示例数据复跑。Study 默认从脚本上级目录的 input/ 或容器 /input 读材料。每个任务使用独立输出和工作目录，文件生成期间只允许一个写入者。
- 构造 Study 后先记录当前输入和代码，保存 partial 状态。重跑前的非 partial 结果备份到 work/previous_result.json。用 with 语句可保留异常类型和停止位置。
- s.grouped 接收已对齐的字典列表。clean=、table=、figure= 只负责文件名。须用其他图型时传 figure=None，自行绘图，并在 finish 的 extras 中登记。若题目不需要分组，直接用原生 Python 计算。
- 默认 s.finish 仅补通用键，调用方字段优先。完整数值保留在计算对象，正文再格式化。封闭结构或指定舍入用 exact=True 并提供全部业务字段。把不允许的额外说明放入报告或工作目录。
- 已交付文件与原始输入在同一上级目录时，运行 `python3 -B output/study.py` 核验，传入其他原始目录用 `python3 -B output/study.py path/to/input`。只核对 run_evidence.json 的记录、哈希和新增输入，不执行分析脚本。对照校验能发现过期结果，不能证明统计选择或文字解释正确。
- 运行 `python3 -B output/run.py` 从原始材料重建。在新目录保留原始输入和全部交付 Python 模块即可。修改数据或规则后按新版本存放，避免混用新旧图表。

## 自定义阶段和回退

不用 Study 时可在脚本中导入 stage_ledger.checkpoint，或用如下等价命令。相对产物路径从 work 算，输出文件用绝对路径。只登记已执行的阶段，保留真实计数和过滤、合并原因。

```bash
python3 -B "$KIT" checkpoint --work /app/work --stage 2 --name clean --status completed --artifacts /app/output/clean.csv --n-in 3 --n-out 2 --note "filter: ND"
python3 -B "$KIT" checkpoint --work /app/work --stage 3 --name analysis --status rolled_back --rollback-to 2 --note "wrong unit conversion"
```

上例回退到阶段 2。按 resume_stage 实际重算并登记清洗、分析及已失效的下游阶段。账本保存历史和哈希，不会替你重算或备份所有旧文件。只有真实失败才回退。自定义代码可以按阶段恢复，Study 入口默认整条复跑。

## 状态与复核

使用题目状态枚举。未指定时，完整为 success，部分可用为 partial，需裁决为 needs_review，完全失败为 failed。非完成态在 uncertainty 或 limits 说明受影响项、原因和恢复方法。区分材料未提供、证据不足和程序运行失败。未报告某个指标本身不等于任务失败。
在 work/ 保存审计结果。确认文件能打开、脚本在新目录能执行、文字数值和图中分组可回算。脚本不会自动改写结果，也不会根据图形外观猜结论。
