# pipeline_rules.md — 五段科研多步骤数据分析速查矩阵

## 一、Stage 1–2：字段对齐、单位换算与哨兵守恒

| 治理维度 | 硬性操作规范 | 常见陷阱与防错边界 |
| :--- | :--- | :--- |
| 编码与表头 | 按 `inspect` 顺序解码（UTF-8-BOM/UTF-16/UTF-8/GBK），跳过前置 `#` 注释行并核对错列行 | 禁盲猜 UTF-8 或逗号分隔；错列行保留诊断不静默丢弃 |
| SQLite 多表 | 扫描全部表，区分主表与字典/元数据辅表；跨表 `JOIN` 与筛选必须在 `change_records` 声明 | 警惕 `TEXT` 列混存带单位数值（如 `"12.5 mg/L"`），需可逆解析 |
| 单位换算 | 仅在单位换算倍率唯一且明确（如 `mg/L ↔ ug/L`）时执行统一换算并保留 `raw_value` | 缺少密度/分子量或单位不明时禁止猜倍率，记入 `uncertainty` |
| 哨兵与缺失 | 严格区分真值 `0` 与哨兵（`NA`/`N/A`/`NaN`/`null`/`ND`/`<LOD`/`-999`/`-9999`） | 严禁把哨兵补 `0` 或均值插补；汇总表严禁反推总体均值/SD/p 值 |
| 去重与守恒 | 检测真实重复须排除 `pk`/`id`/`*_id` 代理键；守恒公式 `n_raw - n_removed == n_after_dedup` | Concrete 原始 25 条重复配比未获 `task.md` 明确指令前禁盲删 |

## 二、Stage 3：统计前提路由、共线性诊断与多重校正

| 分析场景 | 前提探底与首选方法（可按需导入 `scripts/stat_methods.py`） | 违背前提或边界退化路由 |
| :--- | :--- | :--- |
| 两组独立比较 | Shapiro/JB 正态 + Brown-Forsythe 齐性 → Student t / Welch t + Hedges' `g` + 95% CI | 非正态/强偏态 → Mann-Whitney U + Rank-biserial `r` |
| 两组配对比较 | 差值正态性检验 → Paired t + 配对效应量 + 95% CI | 差值非正态 → Wilcoxon 符号秩检验 |
| `≥3` 组比较 | 正态且齐性 → One-way ANOVA + Tukey HSD；正态不齐性 → Welch ANOVA + Games-Howell | 非正态 → Kruskal-Wallis + Dunn-Holm；禁直接套未校正两样本 t |
| 相关性分析 | 双变量连续正态且无极端异常 → Pearson `r` + 95% CI | 偏态/有序/强离群 → Spearman `ρ` + 95% CI |
| 多元 OLS 回归 | 输出 `R²`/`adj_R²`/`F`/系数 `SE`/`t`/`p`/95% CI + 残差正态性 + 逐项 `VIF` | `VIF>=10` 或奇异矩阵显式标 `collinear` / `VIF=null` 并降级提示 |
| 多重比较与小样本 | 组内两两事后校正 × 跨指标 Benjamini-Hochberg FDR（保证 `p_adj >= p`） | `n<3` 或零方差列禁止强算参数检验，仅报描述统计并记入 `uncertainty` |

## 三、Stage 4：发表级无视觉出图与经典数据集避坑

- **无视觉发表级参数**：脚本头部固定 `seed=42` 与 `matplotlib.use("Agg")`；设置 `pdf.fonttype=42`、`ps.fonttype=42`、`svg.fonttype="none"`、`axes.unicode_minus=False`；期刊栏宽单栏 `3.5 in` / 双栏 `7.2 in`，位图预览 `dpi >= 300`。
- **编码与色盲安全**：优先 Okabe-Ito（分类 `≤8` 组：`#0072B2`, `#D55E00`, `#009E73`, `#E69F00`, `#CC79A7`）与 `viridis`/`cividis`（连续），叠加点型/线型冗余；禁用 `jet`/`rainbow` 与纯红绿；定量柱图必须含零基线。
- **缺字与验活**：捕获 `stderr` 若遇 `Glyph ... missing from font`，立刻换可用字体或英文学术标目重绘；严禁声称“肉眼看图”，统一由 `pipeline_kit.py audit` 调用 `media_probe.py`（PNG 逆滤波非空+DPI / PDF `%%EOF` / SVG XML）确定性验活。
- **经典数据集避坑**：① **Iris (`bezdek`)** 禁调 `sklearn`/`seaborn` 内置数据冒充 `/input/`；② **Concrete (`1030` 行)** 未获明确指令前禁盲删 25 条重复配比行，须披露并可做敏感性对比；③ **Wine (`178` 行)** 特征量纲跨 `>1000×`，多变量同图必须 Z-score 标准化或分面独立 Y 轴。

## 四、Stage 5：报告数字同源回填与失败回退分级表

| 故障级别 | 典型触发场景 | 处置动作与 `checkpoint` / `status` 口径 |
| :--- | :--- | :--- |
| L1 可逆方法回退 | 正态/齐性不满足、OLS 奇异共线性、CJK 字体缺字告警 | 记录 `checkpoint --status rolled_back --rollback-to <m>` 后切换非参数/安全字体重算，不删前序产物，主流程完成仍可标 `"success"` |
| L2 局部降级交付 | 某列全空、部分组 `n<3`、无 `matplotlib` 仅交付统计与报告 | 记录 `checkpoint --status degraded`，保留已产出有效文件，诚实置 `"partial"` 并填非空 `limits`/`uncertainty` |
| L3 输入致命阻塞 | `case.json` 损坏、关键表/SQLite 损坏、全列零方差、单位无法换算 | 立即停止编造数据，保留诊断与检查点，诚实置 `"needs_review"` 并写明人工裁决项 |
| L4 不可恢复故障 | 运行环境致命故障导致无法产生任何有效分析结论 | 保留 `checkpoints.json` 与错误日志，置 `"failed"` 并填非空 `limits` 与 `uncertainty` |

- **报告同源回填铁律**：
  1. `analysis_report.md` 中的所有样本量、均值±SD、中位数[IQR]、统计量、`p`/`p_adj`、效应量与 95% CI 必须由脚本直接读取统计 JSON 格式化写入，严禁凭记忆手写或四舍五入后自相矛盾。
  2. 报告正文须依次覆盖：① 数据来源、SHA-256 与清洗变更摘要（`change_records`）；② 双口径描述统计（参数均值±SD 与非参数中位数[IQR]）；③ 假设检验前提（正态/齐性/VIF）与方法路由依据；④ 推断结果、效应量、95% CI 与双层校正解读；⑤ 图表与误差棒口径说明；⑥ 检查点回退记录、适用边界与需人工确认项。
  3. 严格区分统计显著性与实际意义（大样本微弱效应须提示实际意义有限，小样本不显著须提示检验效能受限），严禁无随机化前提下的因果断言或将 95% CI 误读为个体取值范围。

## 五、样本守恒豁免与高频避坑速查

- **样本守恒与合法豁免**：同表清洗须满足 `n_in - n_removed == n_out`；若阶段执行了跨表 `join`/`merge`（一对多或内连接）或条件 `filter`，必须在 `checkpoint --note` 与 `change_records` 中显式声明规则，审计据此豁免纯行差告警。
- **防误判路径与空变更**：单位串（`pg/mL`）、URL（`https://...`）与自然语言 `summary`/`results` 不按文件存在性检查；输入完全洁净无需清洗时 `change_records: []` 合法，无需强行造假变更记录。
- **零空壳与可复跑底线**：所有 `.py` 交付脚本必须通过 `ast.parse` 语法校验、包含真实数据读取与计算逻辑（禁止仅 `print` 占位），并固定随机种子 `seed=42` 支持隔离目录二次复跑。
