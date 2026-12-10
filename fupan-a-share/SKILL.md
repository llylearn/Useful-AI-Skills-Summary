---
name: fupan-a-share
description: 复盘A股——一键执行封板时间线、字母暗示、梯队看板、寻龙看板、历史组合（组合看板）五套既定流程，在同一交易日生成三份单文件 HTML、一份平台分流 HTML、一份组合 HTML 和一份 Excel；梯队看板只保留今日连板天梯并展示老龙/指引/龙二 tag 与周期弹窗，完整保留其余四项的既定产出和验收要求。
whenToUse: 用户说「复盘A股」「A股复盘」「复盘今日A股」或要求一次完成这五项复盘时使用；不要只执行其中一项，也不要改成其他报告。
---

# 复盘A股 · 五件套统一入口

> 触发词：**复盘A股**。用户说出这句话时，直接按本 skill 依次完成五项产出，不再分别询问是否生成。
> 本入口只负责统一编排；五套原实现和原验收规则继续有效。

## 一、固定产出

五项必须使用同一个目标交易日 `<YYYY-MM-DD>`。封板时间线、字母暗示、梯队看板、历史组合的主输出放在 `~/Desktop/临时文件/`；寻龙看板按平台分流：Windows 输出到 `~/Desktop/临时文件/`（平铺，`DESKTOP_DIR` 可覆盖），macOS/Linux 输出到 `~/Documents/A/大A/每日复盘/<年>/<月>月/<日>/`：

| 顺序 | 原 skill | 主产出 | 原留档位置 |
|---|---|---|---|
| 1 | `seal-timeline` | `封板时间线_<YYYY-MM-DD>.xlsx` | `~/.dsh/skills/lianban-duizhao/pipeline/` |
| 2 | `letter-hint` | `字母暗示_<YYYY-MM-DD>.html` | `~/.dsh/skills/letter-hint/pipeline/` |
| 3 | `tidui-kanban` | `梯队看板_<YYYY-MM-DD>.html` | `~/.dsh/skills/lianban-duizhao/pipeline/` |
| 4 | `xunlong-kanban` | `寻龙看板_<YYYY-MM-DD>.html` | Windows：`~/Desktop/临时文件/`；macOS/Linux：`~/Documents/A/大A/每日复盘/<年>/<月>月/<日>/` |
| 5 | `history-combo-derive` | `历史组合_<YYYY-MM-DD>.html`（即「组合看板」） | `~/.dsh/skills/history-combo-derive/pipeline/output/` |

- 文件格式、基本文件名、输出目录和双端 SHA-256 一致性要求均不得改变。
- 同日重跑覆盖同名文件，不添加 `_v2`、`_复盘`、`_更新` 等后缀，不额外建立汇总报告。
- 梯队看板只展示今日梯队，包含老龙/指引/龙二 tag 和首板—断板周期弹窗；不再生成历史对照组。
- 历史组合就是用户口中的「组合看板」，固定文件名 `历史组合_<YYYY-MM-DD>.html`，不因叫法不同改名。

## 二、执行前必须加载完整规则

收到触发词后，先用 `skill` 工具分别加载以下五个 skill，再按其完整指令执行：

1. `seal-timeline`
2. `letter-hint`
3. `tidui-kanban`
4. `xunlong-kanban`
5. `history-combo-derive`

本文件不替代五份原操作手册。涉及字段映射、数据源兜底、样式、事件识别、老龙/指引/龙二周期算法、首板×历史重合口径或验收细节时，以对应原 skill 的当前定版为准；不要凭本摘要重建或简化流程。

## 三、统一日期与环境

1. 用户指定交易日时，五项都使用该日期；未指定时，先确定同一个当天或最近已完成交易日，再贯穿五项执行。
2. 周末、节假日或当天尚无完整交易数据时，按原 skill 规则回退最近交易日；不要让五份文件落在不同日期。
3. Windows 统一使用 `~/.dsh/skills/.venv/Scripts/python.exe`，封板时间线、字母暗示、梯队看板、历史组合的主输出目录为 `~/Desktop/临时文件`；可用原脚本支持的 `DESKTOP_DIR`、`REVIEW_DIR` 或 `--out` 覆盖目录，但不能改文件名。寻龙看板按平台分流：Windows 平铺到 `~/Desktop/临时文件/`（`DESKTOP_DIR` 或 `--out-dir` 可覆盖），macOS/Linux 归档到 `~/Documents/A/大A/每日复盘/<年>/<月>月/<日>/`，文件名固定 `寻龙看板_<YYYY-MM-DD>.html`。
4. 五项串行执行，避免并发抓取触发行情源限流。顺序固定为：封板时间线 → 字母暗示 → 梯队看板 → 寻龙看板 → 历史组合。先完成封板时间线，再让字母暗示复用其有效事件缓存；寻龙看板依赖 `tidui-kanban` 更新到目标日的 `kaipan_history.json` 涨停池，必须排在梯队看板之后；历史组合放最后，它只依赖当日东财涨停池与同花顺历史、不依赖前四项缓存，且同花顺当日池傍晚才更新，越晚跑越准。

## 四、执行与验收

### 1. 封板时间线

严格按 `seal-timeline` 的更新数据流程生成 Excel，并运行 `check_seal_excel.py`。必须保留全部触板股（含收盘未回封）、分钟末确认上板/炸板、封板后大漏单、四张工作表（封板时间线/龙头联动/地域分类/口径说明）、243 个分钟时间点及双端 hash 校验。

### 2. 字母暗示

严格按 `letter-hint` 的流程，以同一日期运行 `letter_hint.py --date <yyyyMMdd>`，再运行 `check_letter_browser.py <yyyyMMdd>`。只保留封至收盘股票，单字母列与任意两字母组合列、排序、弹窗和单文件 HTML 形态均不变。

### 3. 梯队看板

严格按 `tidui-kanban` 的流程更新同一当前交易日并生成 HTML，运行周期算法回归测试、`check.py` 与 `browser_check.py`。只保留今日梯队；自 2024 年起识别老龙/指引/龙二，卡片展示三类 tag，弹窗展示首板至断板、实际领跑日期以及关联龙头名称和龙头周期。

### 4. 寻龙看板

严格按 `xunlong-kanban` 的流程，以同一目标交易日运行 `~/.dsh/skills/xunlong-kanban/pipeline/xunlong.py --date <YYYY-MM-DD>`（默认 5 周窗口、仅主板 60/00、非 ST）。确认终端打印的「窗口 / 涨停 / 单板 / 硬条件 / 低波 / 质量」数量与 HTML 头部统计一致；HTML 可离线打开，卡片与全量表按距中位价升序；Windows 输出到 `~/Desktop/临时文件/寻龙看板_<YYYY-MM-DD>.html`，macOS/Linux 输出到 `~/Documents/A/大A/每日复盘/<年>/<月>月/<日>/`，文件名日期与目标日一致。只产出 HTML，不生成 CSV / Excel。

### 5. 历史组合（组合看板）

严格按 `history-combo-derive` 的流程，以同一目标交易日运行 `~/.dsh/skills/history-combo-derive/pipeline/derive.py --date <yyyyMMdd> --out "$HOME/Desktop/临时文件"`，生成 `历史组合_<YYYY-MM-DD>.html`，并留档到 `pipeline/output/` 同名文件（两边 hash 一致）。核对：今日首板数 = 东财 `lbc == 1` 只数、页面只有一张四列表（当前首板组合 / 历史共同首板日 / 同梯队历史龙头 / 龙头最高连板）、主组合 / 最近重演 / 反例 / 组合内标记齐全、1440 与 390 无横向溢出、无外部资源依赖。只产出 HTML，中间 Markdown 不作为交付文件，不生成 CSV / Excel。

### 6. 汇总检查

- 五份主文件均存在，文件名中的日期一致。
- 封板时间线、字母暗示、梯队看板、历史组合四项主文件与其原留档文件同名且 SHA-256 一致；寻龙看板单端输出，核对平台对应目录（Windows 桌面临时文件平铺 / macOS/Linux 日期归档）与文件名日期即可。
- 各原 skill 的 Python、Excel、周期算法和浏览器验收均真实执行并通过；不得把历史基线当作本次验收结果。
- 若某一项失败，不得声称“五项全部完成”。可继续完成不受影响的独立项，但不得复用其他日期的缓存冒充目标日数据；最终明确列出失败项、原因和已成功文件。

## 五、对话交付

完成后简要报告：

1. 目标交易日；
2. 五份文件的完整路径；
3. 各项验收及双端 hash 是否通过；
4. 梯队看板的老龙/指引/龙二数量；
5. 寻龙看板的「窗口 / 涨停 / 单板 / 硬条件 / 低波 / 质量入围」数量及质量入围个股名单；
6. 历史组合的主组合（历史共同首板日、组合内走出的 4 板+ 龙头）、最近重演与反例；
7. 若有数据源降级或缺字段，按原 skill 要求如实注明。

这些文件仅为公开行情数据整理与历史复盘，不得描述为投资预测或收益承诺。