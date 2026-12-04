# 梯队看板（Windows 本机版）

技能触发词为「梯队看板」「今日梯队」「更新梯队看板」「连板天梯看板」，完整规范见 `../SKILL.md`（技能 id：`tidui-kanban`）。本目录路径仅为兼容封板时间线与字母暗示的共享缓存而保留。

## 当前产出

- 只展示今日封至收盘股票，按连板高度降序分区，不再生成历史对照组。
- 输出 `梯队看板_<YYYY-MM-DD>.html` 到 `~/Desktop/临时文件` 和本目录，双端 SHA-256 一致。
- 卡片名称行右侧展示地域 tag，下一行展示老龙/指引/龙二，随后为封单/成交/占比、领涨概念；弹窗展示老龙周期、指引龙头周期及龙二双方周期。

## 流水线

```powershell
Set-Location "$HOME\.dsh\skills\lianban-duizhao\pipeline"
$PY = "$HOME\.dsh\skills\.venv\Scripts\python.exe"
$env:DESKTOP_DIR = "$HOME\Desktop\临时文件"
& $PY fetch_kaipan.py
& $PY fetch_current.py
& $PY compare_section.py
& $PY fetch_concepts.py
& $PY fetch_turnover.py
& $PY compare_section.py
& $PY -m unittest -v test_leader_cycles.py
& $PY build.py
& $PY check.py
& $PY browser_check.py
```

换交易日修改 `fetch_kaipan.py` 的 `END` / `CUR_DATE`、`fetch_current.py` 的 `CUR_DATE`、`compare_section.py` 的 `CUR_DATE`。历史扫描从 **2024-01-01** 开始，更早年份即使缓存中存在也不参与老龙/指引识别。

## 文件

| 文件 | 用途 |
|---|---|
| `leader_cycles.py` | 首板—断板周期切分、老龙识别与同日首板指引关系 |
| `test_leader_cycles.py` | 周期边界、并列最高、未断板排除与指引阈值回归测试 |
| `compare_section.py` | 生成仅含今日卡片的 `section_data.json`（文件名保留用于兼容现有流水线） |
| `fetch_kaipan.py` | 增量更新 2024 年起开盘啦历史涨停池 |
| `fetch_current.py` | 东财今日涨停池，校验 `qdate` |
| `fetch_concepts.py` | 今日领涨概念、行业、地域及限流兜底 |
| `fill_profile_dc.py` | datacenter 批量补地域/行业 |
| `fetch_turnover.py` | 今日成交额；空历史卡组自动跳过 |
| `build.py` / `template.html` | 单文件梯队页面、老龙/指引 tag 与周期弹窗 |
| `check.py` / `browser_check.py` | 数据、周期、布局、配色、弹窗及双端验收 |

## 口径摘要

- 周期必须从观测到 `lb=1` 的首板开始；下一交易日 `lb` 未严格 +1 即断板，该下一交易日为断板日。
- 龙头周期最高必须至少 5 连板；已断板周期内至少一天达到当日全市场最高连板即为老龙，并列最高也算，当前未断板不提前计入。
- 指引满足任一规则：同一首板日至少 2 个不同老龙；本股二板日与老龙首板日相同且累计至少 2 个不同老龙；本股首板日与老龙二板日相同且累计至少 2 个不同老龙。均排除自身。
- 龙二要求本股首板等于龙头二板，随后逐日严格低一个身位；终点为同日断板或在龙头断板日追平其最高板数。
- 老龙/指引/龙二始终位于同一行，无标签也保留 18px 空行；全部卡片固定为相同高度和宽度。
- 弹窗周期范围统一为首板日至断板日，并保留最后涨停日、最高板和实际领跑范围；龙二另显示本股周期与追平日期。
- 历史重合只用于复盘，不表示因果关系或投资预测。

## 2026-12-04 定版验收

- 今日 37 只，最高 3 板；只保留今日梯队，旧版当日对比文件已由 `梯队看板_2026-12-04.html` 替换。
- 龙头增加最高至少 5 连板门槛后，老龙 3 只：华立股份（12 板）、博菲电气（5 板）、浩欧博（7 板）；东方嘉盛（3 板）、东方海洋（4 板）已移除。
- 指引共 34 只：首板×首板 25 只、本股二板×龙头首板 16 只、本股首板×龙头二板 28 只（三类有重叠）；独立重算名单与 262 个合格老龙周期一致。
- 龙二 3 只：万向德农（关联海鸥住工）、华映科技（2 段跟随）、捷荣技术（1 段跟随）；弹窗展示龙头名称、双方周期和同日断板/追平方式。
- 老龙/指引/龙二始终共用 18px 标签行，空标签也保留；全部卡片固定 150px 高且同视口等宽，无内容裁切。
- 地域 tag 已移至股名同一行并向右对齐；股名占剩余宽度，地域最长占 46% 且超出省略。
- 11 项周期算法测试、Python 数据检查、1440/390 Chrome 布局与弹窗检查通过；双端 hash 前缀 `3e1c75205d705c07`。
