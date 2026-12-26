# 概念压制（concept-suppress）

按当天连板天梯（今日封至收盘涨停股）的「最全概念」做分类看板：**同一概念至少 2 只股票才保留，只有 1 只的概念剔除**。样式参考「字母暗示」——列卡片、连板层级分段、点击个股开弹窗，单文件 HTML、离线可开。

## 触发词

`概念压制`、`概念压制看板`、`按概念给天梯分组`、`哪些概念有两只以上`。

## 口径速览

| 项 | 规则 |
|---|---|
| 股票范围 | 东财涨停池**封至收盘**涨停股（未回封不参与） |
| 概念来源 | `stock_extra.json` 的 `concepts_all`：东财 F10 + 同花顺概念题材 + 大智慧概念板块，合并去重（名称已归一） |
| 保留规则 | 概念在今日天梯中的只数 **≥2 才成列**，**=1 剔除** |
| 列顺序 | 覆盖只数降序 → 列内最高板降序 → 概念名 |
| 列内顺序 | 连板天数分组（高板在上）→ 组内封单比降序 |
| 列头 | 概念名 + `N 只 · 最高 X板` |
| 弹窗 | 板位/行业/首封/封单/成交/封单比/炸板次数 + 该股**全部概念**（chip 标「N 只」，≥2 只高亮） |

## 运行

```powershell
Set-Location "$HOME\.dsh\skills\concept-suppress\pipeline"
$PY = "$HOME\.dsh\skills\.venv\Scripts\python.exe"
# Windows 默认 ~/Desktop/临时文件（DESKTOP_DIR 可覆盖）；macOS/Linux 默认归档 ~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/（REVIEW_DIR 可覆盖复盘根目录）
& $PY concept_suppress.py                    # 默认取 section_data.json 的 cur_date
& $PY concept_suppress.py --date 2026-12-21
& $PY check_concept_browser.py 20261221      # 浏览器验收（需 Chrome）
```

参数：`--date`（默认缓存日期）、`--data-dir`（默认 `~/.dsh/skills/lianban-duizhao/pipeline`）、`--out`（默认 Windows `~/Desktop/临时文件`；macOS/Linux `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`；可用 `DESKTOP_DIR`/`REVIEW_DIR` 覆盖）。

## 输出

- 主输出：Windows 平铺 `~/Desktop/临时文件/概念压制_<YYYY-MM-DD>.html`；macOS/Linux `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/概念压制_<YYYY-MM-DD>.html`
- 留档：`~/.dsh/skills/concept-suppress/pipeline/概念压制_<YYYY-MM-DD>.html`（与主输出 SHA-256 一致）

## 依赖

- 先跑 `tidui-kanban`（`fetch_current.py` → `compare_section.py` → `fetch_concepts.py` → `compare_section.py`），产出 `section_data.json` 与 `stock_extra.json`。
- Python 3.8+；浏览器验收需 `websocket-client` 与本机 Chrome。

## 文件

| 文件 | 用途 |
|---|---|
| `SKILL.md` | 完整操作手册（口径、运行、验收、基线、坑） |
| `pipeline/concept_suppress.py` | 生成单文件 HTML |
| `pipeline/check_concept_browser.py` | 浏览器验收（列数/每列≥2/无溢出/弹窗/chip 数） |

## 验收

`python check_concept_browser.py <YYYYMMDD>` 应打印「浏览器层自检全部通过 ✓」：列数 = 页头「共 N 列」、每列 ≥2 只、板位降序、同板位封单比降序、1440/390 无横向溢出、弹窗概念 chip 数与 payload 一致。

## 基线（2026-12-21）

天梯 86 只；概念 530 个 → 保留 **333 列**、剔除单只概念 **197 个**，覆盖 86/86；最大列「人工智能」46 只（最高 4 板）。

本页仅为公开行情数据整理，不构成投资建议。
