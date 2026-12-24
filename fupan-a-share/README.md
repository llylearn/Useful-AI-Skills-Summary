# 复盘A股（fupan-a-share）

## 用途

触发词 **“复盘A股”**，在同一交易日串行完成六份产出：

1. `封板时间线_<日期>.xlsx`（`seal-timeline`）
2. `字母暗示_<日期>.html`（`letter-hint`）
3. `梯队看板_<日期>.html`（`tidui-kanban`）
4. `寻龙看板_<日期>.html`（`xunlong-kanban`）
5. `历史组合_<日期>.html`（`history-combo-derive`，即“组合看板”）
6. `概念压制_<日期>.html`（`concept-suppress`，概念 × 连板天梯看板）

封板时间线、字母暗示、梯队看板、概念压制的主输出统一为 `~/Desktop/临时文件`，各留档位置和双端 SHA-256 规则沿用子技能，不额外生成汇总报告；**寻龙看板与历史组合按平台分流**：Windows 平铺到 `~/Desktop/临时文件`，macOS/Linux 输出到 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`。概念压制排在梯队看板之后，复用其 `section_data.json`（今日封至收盘涨停池）与 `stock_extra.json` 的 `concepts_all`（三源合并全量概念），规则为同一概念 ≥2 只才成列、只有 1 只的概念整列剔除。

## 文件

- `SKILL.md`：完整编排、统一日期、验收和失败处理规则。
- `使用说明.md`：运行前提与执行顺序。

这是编排技能，不复制六套子流水线。安装和运行前必须分别准备好 `seal-timeline`、`letter-hint`、`tidui-kanban`、`xunlong-kanban`、`history-combo-derive`、`concept-suppress`；本汇总包已提供全部六个子技能目录，其中梯队看板保留在 `lianban-duizhao` 目录，寻龙看板在 `xunlong-kanban` 目录，历史组合在 `history-combo-derive` 目录，概念压制在 `concept-suppress` 目录。

## 验收

六个子技能均须真实完成各自 Python/Excel/算法/浏览器验收；六份主文件日期一致，封板时间线、字母暗示、梯队看板、历史组合、概念压制五项主输出与各自留档 SHA-256 一致，寻龙看板按平台对应目录与日期核对。任一项失败时不得声称六项全部完成，也不得用其他日期缓存冒充。
