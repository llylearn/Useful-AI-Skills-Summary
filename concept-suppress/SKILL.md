---
name: concept-suppress
version: 0.1.0
description: 概念压制——按当天连板天梯（今日封至收盘涨停股）的「最全概念」（东财 F10 + 同花顺概念题材 + 大智慧概念板块合并去重）做分类看板：同一概念至少 2 只股票才保留，只有 1 只的概念剔除；矩阵式列卡片（概念列 × 连板层级），样式参考字母暗示；单文件 HTML，Windows 平铺 ~/Desktop/临时文件，macOS/Linux 归档 每日复盘/<年>/<N>月/<日>。
whenToUse: 用户说「概念压制」「概念压制看板」「按概念给天梯分组」「哪些概念有两只以上」「概念重合/同概念抱团」时使用；默认取当日连板天梯（封至收盘涨停股）与三源合并后的全量概念，只保留 ≥2 只的概念列。
---

# 概念压制 · 概念 × 连板天梯看板

> 触发词：**概念压制**。用户说出这句话时直接执行，不再反问口径。
> 本 skill 同时被「复盘A股」（`fupan-a-share`）编排为第 6 项，与封板时间线、字母暗示、梯队看板、寻龙看板、历史组合使用同一个目标交易日；在复盘A股里排在梯队看板之后执行（复用其 `section_data.json` 的 `cur_cards` 与 `stock_extra.json` 的 `concepts_all`）。
> 一句话：把当天连板天梯上的股票按「最全概念」分类，**一个概念至少 2 只才成列，只有 1 只的剔除**，输出一张按概念分列的看板（样式照字母暗示）。

## 一、固定口径

1. **股票范围**：当天连板天梯 = 东财涨停池**封至收盘**涨停股（`lbc`）；未回封（炸板池）不参与。
2. **概念全集**：`stock_extra.json` 的 `concepts_all` —— 东财 F10 所属概念 + 同花顺概念题材 + 大智慧概念板块合并去重，名称已归一（去末尾「概念」、全角括号转半角、别名合并、括号变体按基名去重）。**不要只用东财 F10**，那样会漏掉「网约车」「无人驾驶」这类只有同花顺/大智慧才有的概念。
3. **保留规则**：按概念分组后统计「今日天梯中同概念只数」，**只保留 ≥2 只的概念列**，**只有 1 只的概念整列剔除**（页头给出剔除个数）。
4. **列顺序**：覆盖只数从多到少；同只数按「列内最高板降序、概念名拼音/字典序」。
5. **列内顺序**：先按连板天数分组（**高板在上**：4板 → 3板 → 2板 → 首板，红底标题 + 只数），组内按**封单比**（收盘封单额 ÷ 全天成交额）从大到小，同封单比按名称。
6. **列头**：概念名（2 行内自动换行）+ `N 只 · 最高 X板`。
7. **个股行**：股票名（粗体）+ 地域（灰）+ 封单比（右侧橙色）。
8. **弹窗**：名称 + 代码、板位/几天几板/行业标签、首封时间、封单额、成交额、封单比、炸板次数，以及**该股全部概念**（chip 后标「N 只」，≥2 只为橙色高亮、只有 1 只为灰色）。
9. **样式**：沿用字母暗示的列卡片版式（`#F3F5F8` 底、白卡 + `#E4E8EE` 边框、列头 `#E8F1FB`、连板组标题红底 `#DC2626`、栅格 `repeat(auto-fit,minmax(118px,1fr))`），单文件、无外部字体/图片/请求，1440 与 390 均无横向溢出。
10. **不产出** CSV / Excel / md，只有一张 HTML。

## 二、运行

```powershell
# Windows
Set-Location "$HOME\.dsh\skills\concept-suppress\pipeline"
$PY = "$HOME\.dsh\skills\.venv\Scripts\python.exe"
$env:DESKTOP_DIR = "$HOME\Desktop\临时文件"
& $PY concept_suppress.py                    # 用 section_data.json 的 cur_date
& $PY concept_suppress.py --date 2026-12-21  # 指定日期（必须与缓存日期一致）
& $PY check_concept_browser.py 20261221      # 浏览器验收
```

```bash
# macOS / Linux
cd "$HOME/.dsh/skills/concept-suppress/pipeline"
"$HOME/.dsh/skills/.venv/bin/python" concept_suppress.py
```

| 参数 | 作用 |
|---|---|
| `--date YYYY-MM-DD` | 目标交易日；默认取 `section_data.json` 的 `cur_date`，与缓存不一致直接报错 |
| `--data-dir DIR` | `section_data.json` / `stock_extra.json` 所在目录，默认 `~/.dsh/skills/lianban-duizhao/pipeline` |
| `--out DIR` | 主输出目录；默认 Windows 平铺 `~/Desktop/临时文件`（`DESKTOP_DIR` 可覆盖），macOS/Linux 归档 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`（`REVIEW_DIR` 可覆盖复盘根目录）；`--out` 覆盖为任意固定目录 |

## 三、输出

- 主输出：Windows 平铺 `~/Desktop/临时文件/概念压制_<YYYY-MM-DD>.html`（`DESKTOP_DIR` 可覆盖），macOS/Linux 归档 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`（`REVIEW_DIR` 可覆盖复盘根目录）；`--out` 可覆盖为任意固定目录，文件名不变。
- 留档：`~/.dsh/skills/concept-suppress/pipeline/概念压制_<YYYY-MM-DD>.html`。
- 双端 SHA-256 必须一致；同日重跑覆盖同名文件，不加 `_v2` 等后缀。

## 四、数据依赖

| 数据 | 来源 | 说明 |
|---|---|---|
| 封至收盘涨停池与卡片字段 | `lianban-duizhao/pipeline/section_data.json` 的 `cur_cards` | 由 tidui-kanban 的 `compare_section.py` 生成：`lb`、`order_amount`、`turnover_amount`、`seal_turnover_pct`、`first_time`、`zbc`、`high_days`、`region`、`industry` |
| 全量概念 | `lianban-duizhao/pipeline/stock_extra.json` 的 `targets[code].concepts_all` | 由 tidui-kanban 的 `fetch_concepts.py` 生成（东财 F10 + 同花顺概念题材 + 大智慧概念板块合并去重） |

- 依赖顺序：先跑 tidui-kanban（`fetch_current.py` → `compare_section.py` → `fetch_concepts.py` → `compare_section.py`），再跑本技能。
- 日期校验：`section_data.json` 的 `cur_date`、`stock_extra.json` 的 `_date` 必须都等于目标日，否则直接退出。
- 浏览器验收依赖本机 Chrome（`CHROME_BIN`）与共享 venv 的 `websocket-client`。

## 五、验收

1. 终端打印：天梯只数、概念总数、保留列数、剔除单只概念数、覆盖只数、最大列只数。
2. HTML 可离线打开、无外部资源；1440 / 390 均 `document.body.scrollWidth <= innerWidth`。
3. 列数 = 页头「共 N 列」= `≥2 只概念`个数；**每列 ≥2 只**（不得出现 1 只的列）；每列只数与 payload 中该概念只数一致。
4. 列内板位不递增、同板位封单比不递减。
5. 弹窗可打开/关闭（遮罩、×、Esc），chip 数 = 该股 `concepts_all` 长度，≥2 只概念高亮数正确。
6. 主输出与留档 hash 一致。
7. `check_concept_browser.py` 全部通过（打印「浏览器层自检全部通过 ✓」）。

## 六、2026-12-21 基线

- 连板天梯 86 只（4板1 / 3板5 / 2板3 / 首板77）；概念 530 个 → 保留 **333 列**，剔除单只概念 **197 个**，覆盖 86/86 只，最大列「人工智能」46 只（最高 4 板）。
- 头部概念：人工智能 46、华为 38、DeepSeek 34、数字经济 32、AI智能体 29、信创 29、机器人 28、云计算 27。
- 浏览器验收：333 列与页头一致、每列 ≥2 只、无溢出（1440 栅格 10 列 / 390 栅格 2 列）、弹窗正常（002045 概念 34 个、≥2 只高亮 31 个）。

## 七、注意（都踩过）

1. **只保留 ≥2 只**：只有 1 只的概念必须整列剔除，不要为了「完整」留单只列。
2. **概念源必须是三源合并的 `concepts_all`**：只用东财 F10 会漏「网约车」「无人驾驶」等；`concepts`（前二）是卡片标签口径，不要拿来分组。
3. **名称已归一**：不要再去重一次「华为概念 vs 华为」——`fetch_concepts.py` 已在生成时归一（东财名也归一）。
4. **板位取 `lb`**：不要用 `high_days`（「几天几板」文本）推算连板天数。
5. **封单比缺数据记 `—`**，排序按 0 处理（排段末），不要用 0.00% 冒充。
6. **同优先级排序要稳定**：同板位按封单比降序，同封单比按名称，保证多次生成顺序一致。
7. **同日重跑覆盖**，文件名固定 `概念压制_<YYYY-MM-DD>.html`。
8. 本页仅为公开行情数据整理，**不构成投资建议**，页脚需保留该表述。
