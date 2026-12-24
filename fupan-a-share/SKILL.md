---
name: fupan-a-share
description: 复盘A股——一键执行封板时间线、字母暗示、梯队看板、寻龙看板、历史组合（组合看板）、概念压制六套既定流程，在同一交易日生成封板时间线 Excel、字母暗示/梯队看板/寻龙看板/历史组合/概念压制五份单文件 HTML；梯队看板只保留今日连板天梯并展示老龙/指引/龙二 tag 与周期弹窗，完整保留其余五项的既定产出和验收要求。
whenToUse: 用户说「复盘A股」「A股复盘」「复盘今日A股」或要求一次完成这六项复盘时使用；不要只执行其中一项，也不要改成其他报告。
---

# 复盘A股 · 六件套统一入口

> 触发词：**复盘A股**。用户说出这句话时，直接按本 skill 依次完成六项产出，不再分别询问是否生成。
> 本入口只负责统一编排；六套原实现和原验收规则继续有效。

## 一、固定产出

六项必须使用同一个目标交易日 `<YYYY-MM-DD>`。封板时间线、字母暗示、梯队看板、概念压制的主输出放在 `~/Desktop/临时文件/`；**寻龙看板与历史组合按平台分流**：Windows 输出到 `~/Desktop/临时文件/`（平铺，`DESKTOP_DIR` 可覆盖），macOS/Linux 输出到 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`：

| 顺序 | 原 skill | 主产出 | 原留档位置 |
|---|---|---|---|
| 1 | `seal-timeline` | `封板时间线_<YYYY-MM-DD>.xlsx`（五张表：封板时间线 / 龙头联动 / 地域分类 / **相似代码** / 口径说明） | `~/.dsh/skills/lianban-duizhao/pipeline/` |
| 2 | `letter-hint` | `字母暗示_<YYYY-MM-DD>.html` | `~/.dsh/skills/letter-hint/pipeline/` |
| 3 | `tidui-kanban` | `梯队看板_<YYYY-MM-DD>.html` | `~/.dsh/skills/lianban-duizhao/pipeline/` |
| 4 | `xunlong-kanban` | `寻龙看板_<YYYY-MM-DD>.html` | Windows：`~/Desktop/临时文件/`；macOS/Linux：`~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/` |
| 5 | `history-combo-derive` | `历史组合_<YYYY-MM-DD>.html`（即「组合看板」） | `~/.dsh/skills/history-combo-derive/pipeline/output/` |
| 6 | `concept-suppress` | `概念压制_<YYYY-MM-DD>.html`（概念 × 连板天梯看板） | `~/.dsh/skills/concept-suppress/pipeline/` |

- **历史组合的输出位置同样按平台分流**（与寻龙看板一致）：Windows 平铺 `~/Desktop/临时文件/`；macOS/Linux 归档 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`。脚本默认已按平台判断，无需手工传目录；需要强制另一种布局时用 `--root`（归档结构）或 `--out`（固定目录）。
- **概念压制已并入本编排（第 6 项）**：同一目标交易日、以梯队看板产出的 `section_data.json`（今日封至收盘涨停池 = 连板天梯）与 `stock_extra.json` 的 `concepts_all`（东财 F10 + 同花顺概念题材 + 大智慧概念板块三源合并去重）为数据源，按「同一概念 ≥2 只才成列、只有 1 只的概念整列剔除」输出概念列 × 连板层级的矩阵看板；主输出 `~/Desktop/临时文件/概念压制_<YYYY-MM-DD>.html`，留档 `~/.dsh/skills/concept-suppress/pipeline/` 同名文件。它必须排在梯队看板之后执行；单独说「概念压制」时仍按 `concept-suppress` 原 skill 独立执行。

- 文件格式、基本文件名、输出目录和双端 SHA-256 一致性要求均不得改变。
- 同日重跑覆盖同名文件，不添加 `_v2`、`_复盘`、`_更新` 等后缀，不额外建立汇总报告。
- 梯队看板只展示今日梯队，包含老龙/指引/龙二 tag 和首板—断板周期弹窗；不再生成历史对照组。
- 梯队看板弹窗的「领涨概念（全量）」为东财 F10 + 同花顺概念题材 + 大智慧概念板块合并去重后的全量概念（卡片仍只展示前二）；封板时间线第四张表「相似代码」把代码后三位数字排序后相同的连板股并成一列（113 含 113、131、311），只列 ≥2 只的列。
- 历史组合就是用户口中的「组合看板」，固定文件名 `历史组合_<YYYY-MM-DD>.html`，不因叫法不同改名。

## 二、执行前必须加载完整规则

收到触发词后，先用 `skill` 工具分别加载以下六个 skill，再按其完整指令执行：

1. `seal-timeline`
2. `letter-hint`
3. `tidui-kanban`
4. `xunlong-kanban`
5. `history-combo-derive`
6. `concept-suppress`

本文件不替代六份原操作手册。涉及字段映射、数据源兜底、样式、事件识别、老龙/指引/龙二周期算法、首板×历史重合口径、概念分组口径或验收细节时，以对应原 skill 的当前定版为准；不要凭本摘要重建或简化流程。

## 三、统一日期与环境

1. 用户指定交易日时，六项都使用该日期；未指定时，先确定同一个当天或最近已完成交易日，再贯穿六项执行。
2. 周末、节假日或当天尚无完整交易数据时，按原 skill 规则回退最近交易日；不要让六份文件落在不同日期。
3. Windows 统一使用 `~/.dsh/skills/.venv/Scripts/python.exe`，封板时间线、字母暗示、梯队看板的主输出目录为 `~/Desktop/临时文件`；可用原脚本支持的 `DESKTOP_DIR`、`REVIEW_DIR` 或 `--out` 覆盖目录，但不能改文件名。**寻龙看板与历史组合按平台分流**：Windows 平铺到 `~/Desktop/临时文件/`（`DESKTOP_DIR` 或 `--out-dir`/`--out` 可覆盖），macOS/Linux 归档到 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`，文件名不变。概念压制同 Windows 平铺 `~/Desktop/临时文件/`（`DESKTOP_DIR` 或 `--out` 可覆盖），macOS/Linux 归档 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`，文件名不变。
4. 六项串行执行，避免并发抓取触发行情源限流。顺序固定为：封板时间线 → 字母暗示 → 梯队看板 → 寻龙看板 → 历史组合 → 概念压制。先完成封板时间线，再让字母暗示复用其有效事件缓存；寻龙看板依赖 `tidui-kanban` 更新到目标日的 `kaipan_history.json` 涨停池，必须排在梯队看板之后；历史组合放最后，它依赖当日东财涨停池缓存（封板时间线留存）、开盘啦 `kaipan_history.json`（梯队看板每日更新至前一交易日）与今日东财池连板高度，因此同样必须排在梯队看板之后；概念压制依赖 `tidui-kanban` 生成的 `section_data.json`（`cur_cards`，`cur_date` 必须等于目标日）与 `stock_extra.json`（`concepts_all`，`_date` 必须等于目标日），同样必须排在梯队看板之后（`fetch_current.py` → `compare_section.py` → `fetch_concepts.py` → `compare_section.py` 已把两份数据更新到目标日）。

## 四、执行与验收

### 1. 封板时间线

严格按 `seal-timeline` 的更新数据流程生成 Excel，并运行 `check_seal_excel.py`。必须保留全部触板股（含收盘未回封）、分钟末确认上板/炸板、封板后大漏单、五张工作表（封板时间线/龙头联动/地域分类/相似代码/口径说明）、243 个分钟时间点及双端 hash 校验。

### 2. 字母暗示

严格按 `letter-hint` 的流程，以同一日期运行 `letter_hint.py --date <yyyyMMdd>`，再运行 `check_letter_browser.py <yyyyMMdd>`。只保留封至收盘股票，单字母列与任意两字母组合列、排序、弹窗和单文件 HTML 形态均不变。

### 3. 梯队看板

严格按 `tidui-kanban` 的流程更新同一当前交易日并生成 HTML，运行周期算法回归测试、`check.py` 与 `browser_check.py`。只保留今日梯队；自 2024 年起识别老龙/指引/龙二，卡片展示三类 tag，弹窗展示首板至断板、实际领跑日期以及关联龙头名称和龙头周期。

### 4. 寻龙看板

严格按 `xunlong-kanban` 的流程，以同一目标交易日运行 `~/.dsh/skills/xunlong-kanban/pipeline/xunlong.py --date <YYYY-MM-DD>`（默认 5 周窗口、仅主板 60/00、非 ST）。确认终端打印的「窗口 / 涨停 / 单板 / 硬条件 / 低波 / 质量」数量与 HTML 头部统计一致；HTML 可离线打开，卡片与全量表按距中位价升序；Windows 输出到 `~/Desktop/临时文件/寻龙看板_<YYYY-MM-DD>.html`，macOS/Linux 输出到 `~/Documents/A/大A/每日复盘/<年>/<月>月/<日>/`，文件名日期与目标日一致。只产出 HTML，不生成 CSV / Excel。

### 5. 历史组合（组合看板）

严格按 `history-combo-derive` 的流程，以同一目标交易日运行 `~/.dsh/skills/history-combo-derive/pipeline/derive_v2.py --date <yyyyMMdd>`（**不传 `--out`**，让脚本按平台自动选择：Windows 平铺 `~/Desktop/临时文件/`，macOS/Linux 归档 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`；需要固定目录时才加 `--out`），生成 `历史组合_<YYYY-MM-DD>.html`，并留档到 `pipeline/output/` 同名文件（两边 hash 一致）。核对：锚点股 = 东财涨停池封至收盘且 `lbc∈1~3`（剔除北交所）的只数与页面统计卡一致；页面为首/二/三板三张三列表（今日锚点股 / 历史同身位日 / 走出 ≥5 连板的龙（身位·当日板位→最高连板，连板天数写在个股 tag 里））；锚点股名称与地域同行左右分列（间隔 12px）、概念 chip 间隔 6px，含封单比（封单额/成交额，梯队看板同源）与今日领涨概念前二；历史龙 tag 内标注所属地域与今日领涨概念前二，若该龙今日也在涨停池则追加「今日N板」红标；锚点股区块间有蓝色隔断行；每条龙身位只能是「同（N 板）」或「低（N-1 板）」、首板组无「低」，锚点股自身走出的龙带「本股」标记；1440 与 390 无横向溢出、无外部资源依赖。只产出 HTML，不生成 CSV / Excel。

### 6. 概念压制

严格按 `concept-suppress` 的流程，以同一目标交易日运行 `~/.dsh/skills/concept-suppress/pipeline/concept_suppress.py`（默认取 `section_data.json` 的 `cur_date`，与缓存日期不一致直接报错，必要时 `--date <YYYY-MM-DD>`），生成 `概念压制_<YYYY-MM-DD>.html`（Windows 主输出 `~/Desktop/临时文件/`，留档 `~/.dsh/skills/concept-suppress/pipeline/` 同名文件，双端 SHA-256 一致），再运行 `check_concept_browser.py <yyyyMMdd>`。核对：终端打印天梯只数、概念总数、保留列数、剔除单只概念数、覆盖只数、最大列只数；列数 = 页头「共 N 列」= ≥2 只概念个数，**每列 ≥2 只**（不得出现 1 只的列）且只数与 payload 一致；列内板位不递增、同板位封单比不递减；列头 `N 只 · 最高 X板`；弹窗（名称+代码、板位/几天几板/行业、首封时间、封单额、成交额、封单比、炸板次数、全部概念 chip，≥2 只橙色高亮）可开可关（遮罩、×、Esc）；1440 与 390 无横向溢出、无外部资源；页脚保留「不构成投资建议」；只产出 HTML，不生成 CSV / Excel / md。

### 7. 汇总检查

- 六份主文件均存在，文件名中的日期一致。
- 封板时间线、字母暗示、梯队看板、概念压制四项主文件与其原留档文件同名且 SHA-256 一致；寻龙看板与历史组合按平台核对目录（Windows 桌面临时文件平铺 / macOS/Linux `<年>/<N>月/<日>` 归档）与文件名日期，历史组合另核与其 `pipeline/output` 留档 hash 一致。
- 各原 skill 的 Python、Excel、周期算法和浏览器验收均真实执行并通过；不得把历史基线当作本次验收结果。
- 若某一项失败，不得声称“六项全部完成”。可继续完成不受影响的独立项，但不得复用其他日期的缓存冒充目标日数据；最终明确列出失败项、原因和已成功文件。

## 五、对话交付

完成后简要报告：

1. 目标交易日；
2. 六份文件的完整路径；
3. 各项验收及双端 hash 是否通过；
4. 梯队看板的老龙/指引/龙二数量；
5. 寻龙看板的「窗口 / 涨停 / 单板 / 硬条件 / 低波 / 质量入围」数量及质量入围个股名单；
6. 历史组合各组（首板/二板/三板）锚点只数、有 ≥5 板龙的锚点数，以及代表性龙（含本股走出的龙）；
7. 概念压制的连板天梯只数、概念总数、保留列数、剔除单只概念数、覆盖只数、最大列概念及只数、头部概念；
8. 若有数据源降级或缺字段，按原 skill 要求如实注明。

这些文件仅为公开行情数据整理与历史复盘，不得描述为投资预测或收益承诺。
