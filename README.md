# CSV Analyzer Skill

把一份 CSV 变成**风格统一、按需裁剪的 HTML 数据分析报告**。这是 CSV Analyzer 的 Agent Skill 版本：自包含、无需安装本体，拖入 Agent 的 skill 目录即可用。

它会先推断每个字段的真实业务含义，必要时向用户提问，然后只做能回答用户问题的分析、只画有意义的图、只渲染承载答案的报告章节——而不是把所有统计和图表一股脑塞进报告。

## 特性

- **语义优先**：结合列名、取值、单位、业务语境推断字段含义与置信度；`attribute_date`（出生/入职日期）不会被误当时间轴。
- **该问才问**：字段含义或用户目标存在关键歧义时才提问，其余自行判断。
- **按需输出**：分析、图表、报告章节都由用户问题驱动，最小化、不堆砌。
- **报告风格统一**：输出与 CSV Analyzer app 一致的浅色 / 靛蓝报告，自包含（图表 base64 内嵌），可独立分享。
- **自包含**：分析工具、Agent 适配层全在本目录内，不依赖外部项目。
- **输入格式**：支持 `.csv`、逗号分隔的 `.txt`、`.xlsx`（含多 sheet）；csv/txt 按逗号解析，不自动识别其它分隔符。xlsx 优先用 `pandas.read_excel`（openpyxl 引擎，类型推断更准），缺 openpyxl 时自动降级到内置解析器。
- **多表分析**：一次读入多个文件 / 一个 xlsx 的多个 sheet，每表独立分析；报告可同时呈现全部表，或只用 `tables` 指定其中几张。
- **分页报告**：顶部可收起导航栏；第一页是总体结论 + 全部表格概览，点击导航进入各表的独立分析页（页内有小节导航与返回总览）。仍是单个自包含 HTML。
- **无表头识别**：采样前 12 行自动判断首行是表头还是数据；无表头时首行不会丢失，列名生成 `col_1…col_n`，返回信封带 `header_mode` / `auto_column_names`。可用 `header=none` / `header=infer` 强制指定。

## 目录结构

```
csv-analyzer-report/
├── SKILL.md                  # Agent 使用说明（工作流 + 决策规则）
├── README.md                 # 本文件
├── requirements.txt          # 运行依赖
├── scripts/
│   ├── run.py                # 自适应入口：自动找/建带依赖的 Python 再执行脚本
│   ├── call_tool.py          # 工具调用 CLI（manifest / read / call / describe）
│   └── build_report.py       # 把工具结果渲染为 HTML 报告
├── agent/                    # Agent 适配层（上下文、manifest、投影、运行时）
├── tools/                    # 分析工具实现（统计、相关性、时间序列、可视化等）
├── references/
│   └── decision_guide.md     # 工具与图表选择、语义推断、提问规则
└── assets/
    └── report_template.html  # 报告模板（CSV Analyzer 风格）
```

## 环境依赖（自动适配，无需手动配置）

所有命令经 `scripts/run.py` 引导，它会**自动寻找一个装齐依赖的 Python**：

1. 环境变量 `CSV_ANALYZER_PYTHON` 指定的解释器（可强制指定）；
2. 上次探测并缓存的选择（`.python_env.json`）；
3. 自动扫描：当前 python → PATH → conda 环境 → `py` 启动器 → 常见安装路径；
4. 若都没有，自动在 skill 目录创建 `.venv` 并按 `requirements.txt` 安装依赖（首次稍候，之后走缓存）。

依赖（`requirements.txt`）：`numpy>=2.0` `pandas>=2.2` `scipy>=1.14` `matplotlib>=3.8`，以及 xlsx 引擎 `openpyxl>=3.1`。

- 启动 `run.py` 的 `python` 可以是任意能运行的解释器（它本身只用标准库）。
- 想换解释器或重新探测：设置 `CSV_ANALYZER_PYTHON`，或删除 `.python_env.json`。
- 不想要自动生成的 `.venv` / 缓存？它们是运行产物，可随时删除，不影响 skill。

## 安装

把本目录（或 `csv-analyzer-report.zip` 解压后的 `csv-analyzer-report/`）整个放进 Agent 的 skill 目录，例如：

```
~/.workbuddy/skills/csv-analyzer-report/
```

确保 `SKILL.md` 位于该目录根层即可。拖进去后即可使用——首次调用会自动探测/准备 Python 环境，无需手动安装依赖。

## 使用流程

Agent 的完整规则见 `SKILL.md`。所有命令统一用 `python <skill>/scripts/run.py scripts/<脚本> ...` 的形式（`<skill>` 指本目录路径）；开头的 `python` 任意可用即可，run.py 会挑正确的解释器执行。手动调用示例：

**1. 查看可用工具**

```bash
python <skill>/scripts/run.py scripts/call_tool.py manifest
```

**2. 读取数据**（记下返回的 `session_id`，后续都要用）

```bash
# 单表：csv / 逗号分隔 txt / xlsx（xlsx 默认读取全部 sheet）
python <skill>/scripts/run.py scripts/call_tool.py read "/path/to/data.csv"

# 多表：多个文件（可混合 csv/txt/xlsx），每个表一个独立 session
python <skill>/scripts/run.py scripts/call_tool.py read "/path/a.xlsx" "/path/b.csv" "/path/c.txt"
# 只要 xlsx 的指定 sheet
python <skill>/scripts/run.py scripts/call_tool.py read "/path/a.xlsx" 'sheets=["销售","员工"]'
# 无表头文件默认自动识别；如需强制：header=none（首行是数据）/ header=infer（首行是表头）
python <skill>/scripts/run.py scripts/call_tool.py read "/path/no_header.csv" header=none
```

无表头被识别时，首行会作为数据保留，列名依次为 `col_1, col_2, ...`；返回信封的
`header_mode="none"`、`auto_column_names=true`，并在 `warnings` 中提示。若首行是纯文字
（无法与表头区分）或表头本身就是数字（如 2020、2021），请显式指定 `header` 参数。

多表时返回的 `data.sessions` 里每项带自己的 `session_id`、`key`、`label`、`sheet`、
行列数与前 5 行。步骤 3–5 对每个表分别用其 `session_id` 调用即可。xlsx 默认走
`pandas.read_excel(engine="openpyxl")`，日期/数值由 pandas 直接推断；若当前解释器没装
openpyxl，会自动降级到内置零依赖解析器，并在 stderr 提示安装命令。

**3. 画像 + 判断语义**

```bash
python <skill>/scripts/run.py scripts/call_tool.py call <session_id> profile
```

**4. 按需调用分析工具**（示例：时间序列、相关性）

```bash
python <skill>/scripts/run.py scripts/call_tool.py call <session_id> time_series 'datetime_column="date"'
python <skill>/scripts/run.py scripts/call_tool.py call <session_id> correlation
```

**5. 只生成需要的图**

```bash
python <skill>/scripts/run.py scripts/call_tool.py call <session_id> visualization 'plot_types=["time_series"]'
```

`plot_types` 可选：`histogram` `boxplot` `bar` `scatter` `heatmap` `time_hourly` `time_weekday` `time_daily` `time_series`。**务必显式传入**，省略则会生成全部图。

**6. 生成报告**

把上述调用的信封 JSON 收集成一个列表（可首置一个 `__context__` 对象，见下），写入 `collected.json`：

```bash
python <skill>/scripts/run.py scripts/build_report.py collected.json report.html [charts_dir] [theme=light|dark]
```

产出的 `report.html` 自包含、无外部依赖，直接用浏览器打开。多表时报告按页面组织：
第一页「总体结论与全部数据概览」，其余每表一页；顶部导航可收起，点击即切换页面，
表页内还有小节导航和「返回总览」。仍是单个 HTML 文件，方便直接分享。
报告支持**日间 / 夜间双主题**：右上角「夜间 / 日间」按钮可随时切换，选择会被记住；
生成时的默认主题由 `__context__.theme` 或命令行 `theme=dark` 决定。

## 可用工具

`read_dataset`、`profile`、`override_types`、`preprocess`、`statistics`、`quality`、`missingness`、`time_analysis`、`time_series`、`correlation`、`visualization`、`interactive_charts`、`get_manifest`。

每个工具返回统一信封：`tool` / `status` / `session_id` / `summary` / `data` / `warnings` / `next_suggested_tools`。`status=blocked` 表示缺前置工具（看 `data.missing_prerequisites` 补齐后重试），**不是**分析结论。

## 用 `__context__` 定制报告

在 `collected.json` 列表最前面加一个 `__context__` 对象，可以写面向普通人的结论、指定报告只显示哪些章节，并设置默认主题：

```json
{
  "tool": "__context__",
  "status": "ok",
  "data": {
    "user_question": "这几个月的销售走势怎么样？",
    "plain_conclusion": "整体生意在稳步向好：销售额、利润和评分都在持续上升。",
    "points": ["销售额与利润同步增长。", "评分一路上扬，表现稳定。"],
    "sections": ["verdict", "charts"],
    "theme": "light"
  }
}
```

- `plain_conclusion` / `user_question` / `points`：报告开头的「结论速览」，用大白话回答用户问题，数字须来自工具结果。
- `theme`：可选 `light`（日间，默认）或 `dark`（夜间）。也可写作 `day` / `night` / `日间` / `夜间`。生成后仍可在报告右上角一键切换。
- `sections`：只渲染指定章节，可选 `verdict` `overview` `understand` `findings` `charts` `limits`。省略则渲染所有非空章节（无统计的 findings、无图的 charts 会自动隐藏）。
  - 只要图 → `["verdict", "charts"]`
  - 变量关系 → `["verdict", "findings", "charts"]`
  - 数据质量 → `["verdict", "understand", "findings", "limits"]`
- `tables`（多表时）：只写指定表，按 `key` / `label` / `session_id` / sheet 名匹配。省略则写全部表。
  - 只要某 sheet → `"tables": ["销售"]` 或 `["a.xlsx :: 销售"]`
  - 只要某几个文件 → `"tables": ["b.csv", "c.txt"]`
  - 每张表各自渲染概览/变量/发现/图表，顶部结论速览仍汇总全局。

## 在对话里展示交互式 Chart.js 图表

`interactive_charts` 复用原 app「数据 payload → Chart.js 配置」的思路，但只生成少量图表，
并输出可直接内嵌到 Agent 回复的 HTML 片段（不是完整网页）：

```bash
python <skill>/scripts/run.py scripts/call_tool.py call <sid> interactive_charts 'chart_types=["histogram","category","time"]' max_points=1200
# 或导出片段到文件
python <skill>/scripts/run.py scripts/chart_widget.py <sid> charts_fragment.html
```

返回信封里的 `data.widget_html` 使用 cdnjs 的 Chart.js 4.4.1，按宿主界面的浅色/深色主题
自动配色；数据会按 `max_points` 抽样，避免把大表整包塞进对话。Agent 应把这个片段直接交给
内嵌组件渲染，不要当普通文本贴出来，也不要再包一层 `<html>/<body>`。

## 核心红线

1. 一切以满足用户当前问题为准，分析 / 图表 / 章节都最小化。
2. `attribute_date`（出生、入职、到期等）禁止做时间序列。
3. 标识符列不进统计、不画图；没跑相关分析不要画热力图。
4. 不虚构数字——报告里每个数值都来自工具结果。
5. 用户没要图时，0 张图是正确答案。

详细决策规则见 `references/decision_guide.md`，Agent 工作流见 `SKILL.md`。
