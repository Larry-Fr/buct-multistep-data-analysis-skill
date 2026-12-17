# 科研多步骤数据分析 Skill v3

## 好任务

一次检测可能有多个标签版本，两个相同读数也可能来自独立实验。错选连接键或误删一行，图表和结论就会一起偏移。研究人员需要知道哪些样本进入了比较、每个数字怎样算出，以及数据变化后哪些结果已过期。

## 好作品

将本目录作为 Skill 加载。输入为任务说明、case.json、原始表或 SQLite 库及数据字典。使用 Python 3.11+，基本流程只需标准库。可选 SciPy 会影响部分推断方法，报告中应保留实际方法和版本。

1. 按 SKILL.md 运行 inspect。核对字典、分析单位、主表、版本、配对和异常规则。探针只提示风险，不能决定哪个重复记录应删除。
2. 用本题的 Python 脚本清洗并解释数据。分组分析可用 --portable，随成品复制三个模块。Study 从同一批记录生成清洗表、分组统计、均值与样本标准差图、报告表格和逐阶段文件摘要。报告正文与业务字段由调用者填写。配对或其他图型见 references/pipeline_rules.md。
3. 运行入口和 audit，独立复算主结果。审计检查契约、文件、阶段和部分数字。核对哈希只能发现文件变化，不能验证统计设计。严格限制附加文件时省略 --portable，采用 FORMAT.md 的自定义阶段。
4. 交接后用 study.py 定位最早变化的阶段。修正原因后运行入口从头重建。中断时查看 result.json 中的部分结果和 work/checkpoints.json。自定义流程可用 checkpoint 回退，须实际重算失效的下游。保留原始输入和全部交付 Python 文件。

### 最小调用示例

在空目录建立 input/case.json，内容为 `{"case_id":"demo"}`。将以下示例保存为 input/measurements.csv。sample 是字符串样本号，arm 是组别，reading 单位为 mg/L。仅本例规定 ND 不纳入计算。

```csv
sample,arm,reading
001,A,2
002,A,4
003,B,ND
004,B,0
005,B,4
```

将 KIT 替换成 scripts/pipeline_kit.py 的实际路径。先执行第一条命令，再把 SKILL.md 中唯一的 Python 示例保存为 output/run.py，继续执行余下命令。

```bash
python -B KIT inspect --input input --work work --out work/inspect.json --portable output
python -B output/run.py
python -B KIT audit --input input --work work --output output --report work/audit.json
python -B output/study.py input
```

示例输出中，clean.csv 保留 4 行，包括真零。result.json 的 groups.A.mean 为 3，groups.B.mean 为 2，change_records 记录排除的 003。report.md、groups.csv 和 means.svg 来自同一次计算。将 004 改为 2 后，核验应提示阶段 1 发生变化。重跑入口后 B 组均值应为 3。

## 好效果

本地使用 UCI Iris、Wine 和 Concrete 全量记录，自拟了并列秩检验、多版本连接和 SQLite 重复记录敏感性分析三个任务。Wine 加入本地模拟的修订、混合单位和质控异常。每组每题独立运行三次，同轮输入、模型设置、Python 标准库和工具权限一致。以下是实测对照，不能推算平台得分。

| 条件 | 原始交付、独立复跑、改值复跑各通过 | 耗时中位数 | 工具调用中位数 | 输出 token 中位数 | 文件摘要完整 |
|---|---:|---:|---:|---:|---:|
| 无 Skill | 9/9 | 222.40 秒 | 8 | 9201 | 5/9 |
| v2 | 9/9 | 213.63 秒 | 10 | 8615 | 6/9 |
| v3 | 9/9 | 146.24 秒 | 7 | 5634 | 9/9 |

逐行复算样本、组别、主估计和统计量，核对报告与图中均值及样本 SD。三组主结果均正确。按任务与轮次配对，v3 在 9 次中都快于另两组。相对无 Skill，耗时中位数下降 34.2%，入口代码字节数中位数下降 46.1%。未缓存输入 token 中位数从 24431 增至 30903，含复用模块的交付 Python 总量中位数从 19659 增至 63890 字节。

文件摘要完整指交付中能找到原始数据、入口、清洗表、图、报告及主结果的 SHA-256。各组均可手工核对已有摘要。另在 v3 的 9 个交付副本中逐一改动原始数据、代码、清洗表、统计表、图、报告和主结果，随交付的核验器在 63 次测试中均定位到对应阶段，不执行分析或修改文件。这项故障注入只验证定位能力。

对照使用本地 Codex，计时为首次操作至最后检查。每次均低于 900 秒。日志可见每次 7 至 12 个用量事件，官方模型请求数未测。没有访问正式案例或平台白板。三题都适合分组分析，其他任务的增益仍需验证。
