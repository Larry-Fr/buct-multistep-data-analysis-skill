# 科研多步骤数据分析 Skill v2

## 好任务

同一个受试者的两次检测可能用了不同单位。按行相减会把不同人配成一对，漏掉缺失标记又会把有效样本数报大。科研人员需要能追溯到原始行的结论，也需要知道修改一条清洗规则后哪些产物必须重算。

本工具适用于 CSV、TSV、JSON、SQLite 的分析和复核。用户提供原始材料、字段字典和分析目标。Agent 根据任务编写可复跑脚本，说明配对、单位、缺失、统计和图表口径，保留过程文件及证据。工具不代替领域判断，也不从汇总表推造个体数据。

## 好作品

Python 3.11+，无需安装第三方依赖。将目录作为 Skill 加载，入口见 SKILL.md。可用时使用 SciPy 辅助统计。图件由分析脚本生成。脚本和文档均随版本提供。

- `pipeline_kit.py inspect` 汇总输入、编码、表结构和输出要求。`data_probe.py` 将无法确定的小数逗号标记为待核对，保留原值。
- `stat_methods.py` 提供可选统计方法。配对前须由调用方按 ID 对齐。配对非参数估计在样本量不超过 1000 时使用 Walsh 均值的中位数，更大的样本明确标为差值中位数。请读取返回的估计量名称和区间。
- `stage_ledger.py` 管理检查点。调用 `pipeline_kit.checkpoint` 在脚本中登记各阶段的真实产物。回退使目标及其下游失效。按 `resume_stage` 重新计算并登记，不能仅更新状态。保留历史记录及哈希，旧文件的内容须由调用方另存版本。同一个工作目录仅用一个写入者。
- `pipeline_kit.py audit` 检查声明路径、必要字段、计数、脚本和检查点，调用 `media_probe.py` 检查媒体格式。它只抽查报告数字，不验证全部统计假设。完整核对仍需复算。常用 Schema 子集见 FORMAT.md。

### 可运行的最小示例

以下仅演示接口。将代码保存到 Skill 根目录的临时脚本并用 Python 运行。示例输入含两个数和一个缺失值，单位相同。真实任务请换成实际文件和字典。

```python
import csv, json, subprocess, sys, tempfile
from pathlib import Path
from statistics import mean

scripts = Path("scripts").resolve()
sys.path.insert(0, str(scripts))
from pipeline_kit import checkpoint

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    src, work, out = [root / name for name in ("input", "work", "output")]
    for folder in (src, work, out):
        folder.mkdir()
    (src / "case.json").write_text(json.dumps({"case_id": "demo"}))
    raw = src / "readings.csv"
    raw.write_text("mg\n2\nNA\n4\n")
    cmd = [sys.executable, "-B", str(scripts / "pipeline_kit.py")]
    common = ["--input", str(src), "--work", str(work)]
    subprocess.run(cmd + ["inspect", *common], check=True)
    with raw.open() as f:
        rows = list(csv.DictReader(f))
    checkpoint(work, 1, "read", artifacts=[raw], n_out=len(rows))
    kept = [float(row["mg"]) for row in rows if row["mg"] != "NA"]
    clean = work / "clean.json"
    clean.write_text(json.dumps(kept))
    checkpoint(work, 2, "filter", artifacts=[clean], n_in=len(rows),
               n_out=len(kept), note="filter: exclude NA")
    stats = {"n": len(kept), "mean_mg": mean(kept)}
    table = out / "stats.json"
    table.write_text(json.dumps(stats))
    checkpoint(work, 3, "mean", artifacts=[table], n_out=len(kept))
    report = out / "report.md"
    report.write_text("n={n}, mean={mean_mg} mg".format(**stats))
    checkpoint(work, 5, "report", artifacts=[report])
    result = dict(case_id="demo", status="success", sources=[raw.name],
                  change_records=[{"line": 3, "reason": "NA"}],
                  uncertainty=["Descriptive only"], stats_path=table.name,
                  report_path=report.name, **stats)
    (out / "result.json").write_text(json.dumps(result))
    subprocess.run(cmd + ["audit", *common, "--output", str(out)], check=True)
    print(report.read_text())
```

示例末行输出为 `n=2, mean=3.0 mg`。该任务不要求图件，因此跳过阶段 4。示例临时目录自动释放，正式分析应使用持久目录。

## 好效果

v1 的本地脚本用预设错误构造对照，不能据此估计真实 Agent 增益。v2 分开评估审计能力、端到端复跑和独立 Agent 的实际交付。


| 本地条件 | 样本量和主结果正确 | 原始输入独立复跑 | 改值后结果随之更新 | 耗时中位数 | 工具事件中位数 |
|---|---:|---:|---:|---:|---:|
| 无 Skill | 9/9 | 7/9 | 7/9 | 75.11 秒 | 7 |
| v1 | 9/9 | 9/9 | 9/9 | 90.42 秒 | 10 |
| v2 候选版 | 9/9 | 9/9 | 9/9 | 83.08 秒 | 9 |

本地 Codex 独立会话使用相同的三个自建任务，每组每题重复三次。子会话调用 Python 受限，多次用 PowerShell 生成结果，再在主机独立执行脚本。因此不能直接推断 DeepSeek Harness 上的增益。无 Skill 组两次依赖输出目录旧快照，补回快照后能复现原值。v2 候选版维持了 v1 的复算表现，按案例和轮次配对，9 次中有 7 次快于 v1，但仅 2 次快于无 Skill。未观察到主结果正确率提升。

另用 12 个针对已知问题的本地审计用例检查误报与漏报，v1 判对 4 个，v2 判对 12 个。用例覆盖路径、回退、过期哈希、嵌套类型、可选属性和正常交付。此结果只衡量审计器。发布版补充了成功状态说明与审计保护，经回归验证，尚未重新做整组 Agent 对照。
