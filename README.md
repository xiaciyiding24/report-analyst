# 上市公司定期报告解读 Skill

<a id="top"></a>

![封面：上市公司 定期报告解读 — Listed Company Report Analyst](assets/cover.png)

> **中文** · 上市公司财报解读：自动取定期报告，纵向趋势 + 同业对标 + 五维量化评分 + 财务红旗体检
>
> **English** · Listed-company report analyst: auto-fetch filings, multi-period trends, peer benchmarking, five-dimension quant scoring and financial red-flag checks

**Start here / 从这里开始** · [⚡ Quickstart / 30 秒上手](#quickstart) · [English](#english) · [Download ZIP / 下载](https://github.com/xiaciyiding24/report-analyst/releases/latest/download/report-analyst.zip) · [All 30 Skills / 全部合集](https://github.com/xiaciyiding24/xiaciyiding24)

**中文** · [English](#english)

---

<!-- quickstart:start -->
## ⚡ 30 秒上手 · 30-second quickstart

**1. 让 Agent 自己装（推荐）**：把本仓库链接发给支持 `SKILL.md` 的 Agent（Claude Code / Codex / WorkBuddy 等），直接说：

> 帮我安装这个 Skill：https://github.com/xiaciyiding24/report-analyst。阅读 SKILL.md 后，用 report-analyst 解读贵州茅台最新年报，并导出研报。

**Let your Agent install it (English)**: send this repo URL to a `SKILL.md`-compatible Agent and say:

> Install this skill: https://github.com/xiaciyiding24/report-analyst. Read SKILL.md and help me with my first task.

**2. 下载 ZIP / Download ZIP**

[![Download ZIP](https://img.shields.io/badge/Download_ZIP-2ea44f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/report-analyst/releases/latest/download/report-analyst.zip) [![All 30 Skills](https://img.shields.io/badge/All_30_Skills-0969da?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/xiaciyiding24)

⭐ [喜欢就点个 Star / Star this repo](https://github.com/xiaciyiding24/report-analyst/stargazers) — 你的 Star 会帮助更多人发现这个 Skill。/ Your star helps more people discover it.

解压后，把仓库根目录（`SKILL.md` 所在处）放进 Agent 的 Skills 目录；也可以从命令行安装：

```bash
# 一条命令安装（推荐，自动识别 SKILL.md）/ one-command install via skills CLI
npx skills@latest add xiaciyiding24/report-analyst
# 或者 / or clone the repo
git clone https://github.com/xiaciyiding24/report-analyst.git
```

**English**: unzip the download and put the repository root (where `SKILL.md` lives) into your Agent’s skills directory, or run the git clone command above.

**环境 / Requires**：Python · see requirements.txt · [完整说明 / Docs ↓](#english) · [回到顶部 / Top ↑](#top)
<!-- quickstart:end -->

---
**版本：** v1.2.0  
**技能名称：** report-analyst  
**功能：** 自动获取上市公司定期报告（季报/半年报/年报），进行全面的纵向+横向对比分析，量化评分，导出多种格式文件，并支持知识库同步。

---

## 核心能力

### 数据获取
- **东方财富 F10**：财务报表（利润表、资产负债表、现金流量表）+ 关键指标（ZYZB）
- **巨潮资讯**：定期报告公告（含 PDF 原文链接）
- **业绩预告/快报**：提前捕捉业绩变化
- **新闻舆情**：公司新闻 + 情感分析（正面/中性/负面）

### 分析能力
- **纵向对比**：与上年同期/上一报告期对比，识别同比/环比变化
- **横向对比**：自动识别同行业公司，对标关键指标（营收、净利、ROE、毛利率等）
- **趋势分析**：多期 CAGR、连续增长期数、拐点识别
- **科目异动雷达**：三大报表关键科目同比异动（阈值30%）
- **杜邦分解**：净利率 × 周转率 × 杠杆 = ROE
- **财务红旗体检**：现金流背离、应收异常增长、扣非亏损、商誉占比、高杠杆等7项规则
- **量化评分**：五维度（盈利30%/成长25%/偿债15%/营运15%/现金流15%）→ A+/A/B+/B/C/D 评级
- **解读引擎**：亮点/风险/异动/趋势/共性/差异 自动生成结构化中文解读
- **批量分析（v1.2）**：`batch` 一次跑多股票 × 多报告期，按综合分排行，单目标失败隔离，支持 `--json` / `--csv-out` 汇总导出
- **本地评分历史（v1.2）**：`history` 直读本地 SQLite 评分快照，按报告期真实时序回溯得分/评级/五维走势，无需登记知识库

### 导出格式
- **Word (.docx)**：完整报告，含图表，中文 eastAsia 字体设置
- **PDF**：reportlab CJK TTF 注册，杜绝乱码
- **PPT**：封面→分节内容页（表格/图片/要点），latin+ea 双字体
- **Excel (.xlsx)**：核心指标/纵向对比/横向对比/科目异动/五维评分/财务红旗/新闻舆情 7个 sheet
- **Markdown**：知识库友好格式
- **HTML**：自包含单文件，图表 base64 内嵌

### 知识库同步（11类）
- **本地**：markdown（通用目录）、obsidian（frontmatter + 双链 MOC）、sqlite、json、csv
- **联网**：ima（腾讯，三态幂等）、dify、notion、yuque（语雀）、siyuan（思源）、flomo

---

## 快速上手

### 离线 Demo（无需联网）
```bash
python scripts/cli.py demo
```

### 完整分析
```bash
python scripts/cli.py analyze 600519 2024A --formats word,pdf,ppt
python scripts/cli.py analyze 600519 --period 2024A --json   # --period 与位置参数等价
```

### 横向对比
```bash
python scripts/cli.py report 600519 2024A --peers 000858,600809
```

### 批量分析与评分排行（v1.2）
```bash
python scripts/cli.py batch 600519,000858,600809 2024A
python scripts/cli.py batch 600519 2024A,2024Q3,2024H1 --csv-out D:/reports/batch.csv
python scripts/cli.py batch 600519 2024A --json
```

### 本地评分历史（v1.2，无需知识库）
```bash
python scripts/cli.py history 600519
python scripts/cli.py history 600519 --json
```

### 知识库推送
```bash
python scripts/cli.py kb add md markdown D:/notes
python scripts/cli.py kb push md --code 600519 --period 2024A
python scripts/cli.py kb pull md --code 600519
```

### 报告期写法
`2024A`/`2024年报`、`2024H1`/`2024半年报`、`2024Q1`/`2024一季报`、`2024Q3`/`2024三季报`

---

## 目录结构

```
report-analyst/
├── scripts/
│   ├── cli.py              # 命令行入口（含 batch / history）
│   ├── pipeline.py         # 端到端分析流水线
│   ├── financials.py       # 财务指标计算 + 红旗体检
│   ├── compare.py          # 纵向/横向对比
│   ├── trends.py           # 多期趋势分析
│   ├── quantify.py         # 五维量化评分
│   ├── insights.py         # 规则解读引擎
│   ├── charts.py           # matplotlib 图表（中文安全）
│   ├── models.py           # 数据模型
│   ├── normalize.py        # 代码规范化/数字清洗
│   ├── config.py           # 全局配置
│   ├── store.py            # SQLite 缓存
│   ├── http_util.py        # 统一网络传输层
│   ├── fonts.py            # 中文字体三端注册
│   ├── source_*.py         # 数据源：eastmoney / cninfo / news / pdf_report
│   ├── export_*.py         # 六格式导出：document / word / pdf / ppt / excel / markdown / html
│   └── kb_*.py             # 知识库：adapters / sync / render / reader / http / ima_client
├── tests/                  # 全量 pytest 测试（含 v1.2 回归）
├── sample/                 # 离线 demo 样本数据
├── references/             # 数据口径与评分规则
├── templates/              # 知识库笔记模板
├── SKILL.md                # 技能文档
└── runtests.py             # 测试运行器
```

---

## 设计红线

1. **零网络依赖测试**：全部网络经 `Transport` 注入，测试 100% 离线
2. **二进制文件隔离**：图表 PNG 与导出文件默认落在 skill 包外（`~/.report-analyst/outputs`）
3. **中文字体三端统一**：微软雅黑→苹方→华文黑体→文泉驿→Noto→Source Han→SimHei
4. **知识库失败隔离**：单目标异常不拖垮其余目标
5. **幂等同步**：通过 hash + 远端ID 实现三态（created/updated/unchanged）

---

## 环境变量

| 变量 | 用途 |
| ---- | ---- |
| `REPORT_ANALYST_DATA_DIR` | SQLite 缓存目录（默认 `~/.report-analyst/data`） |
| `REPORT_ANALYST_OUT` | 报告输出目录（默认 `~/.report-analyst/outputs`） |
| `REPORT_ANALYST_CHARTS_DIR` | 图表 PNG 目录（默认系统 tempdir） |
| `REPORT_ANALYST_CN_FONT` | 指定中文字体文件/字体名 |
| `REPORT_ANALYST_CACHE_TTL` | 缓存秒数（默认21600） |
| `IMA_CLIENT_ID` / `IMA_API_KEY` | ima 凭证 |
| `DIFY_API_KEY` / `DIFY_BASE` | Dify Dataset API |
| `NOTION_TOKEN` | Notion integration token |
| `YUQUE_TOKEN` | 语雀 API token |
| `SIYUAN_ENDPOINT` / `SIYUAN_TOKEN` | 思源本地 API |
| `FLOMO_WEBHOOK` | flomo webhook URL |

---

## 测试

```bash
# 运行全部测试
python runtests.py

# 运行特定测试文件
python -m pytest tests/test_financials.py -v
```

---

## 依赖

- Python 3.9+
- matplotlib（图表）
- python-docx（Word）
- python-pptx（PPT）
- reportlab（PDF）
- openpyxl（Excel）
- Pillow（图片处理）
- pytest（测试）

```bash
pip install -r requirements.txt
```
## English

**Listed-company periodic-report analyst (v1.2).** Given a stock code and reporting period, automatically fetches the matching quarterly/semiannual/annual reports (three statements, key indicators, earnings preannouncements, filing links) and related news sentiment; runs vertical comparisons (YoY/QoQ/multi-period trends/account-movement radar), horizontal peer benchmarking with percentile ranks, five-dimension quant scoring (profitability/growth/solvency/operations/cash flow) with rating history, and a financial red-flag check (cash-flow divergence, receivables/inventory anomalies, goodwill, audit opinions, dividend plans).

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>

---



## 使用边界 / Usage boundaries

- **中文**：请先阅读 `SKILL.md` 与仓库内的 `references/`；核验输入、来源、假设与输出，再用于实际决策。涉及外部发送、提交、付款、投资或隐私数据时，最终操作由用户确认。
- **English**: Read `SKILL.md` and the repository references first. Verify inputs, sources, assumptions and outputs before acting. For external messages, submissions, payments, investments or private data, the user should make the final decision.

## License / 许可

MIT License © 2026 xiaciyiding24 · 可自由使用、复制、修改、合并、发布、分发、再许可及销售，须保留版权与许可声明。见 [LICENSE](LICENSE)。

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>
