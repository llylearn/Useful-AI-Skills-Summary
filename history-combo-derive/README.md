# history-combo-derive

## 用途

以**今日首板、二板、三板涨停票**为锚点，回看近两年（2024-01-01 起）该股自己每次站上**同身位**的历史交易日；在那些历史日里，找出**同身位（N 板）或低一个身位（N-1 板）**、最终走出**至少 5 连板**的龙，输出首/二/三板三张三列表的单文件 HTML。

触发词：**历史组合**、**组合看板**、同身位历史龙复盘。
本技能同时被「复盘A股」（`fupan-a-share`）编排为第 5 项，与封板时间线、字母暗示、梯队看板、寻龙看板共用同一个目标交易日。

每条龙的信息直接写在个股 tag 里：`名称·同N板→最高连板｜地域｜概念一·概念二`；若该龙今日也在涨停池，tag 内追加红底「今日N板」标。锚点股一格内含封单比（封单额/成交额）与今日领涨概念前二，锚点股之间插入蓝色隔断行。

龙是历史复盘结果，不是对今天股票的预测，也不构成投资建议。

## 目录与依赖

- `SKILL.md`：完整口径、样式规格（跨机复现逐项数值）与验收规则，**迁移后以这份为准**。
- `使用说明.md`：面向人的上手说明与排坑。
- `pipeline/derive_v2.py`：**唯一主脚本**（v2 口径）。纯离线计算，读缓存不联网；仅当补齐历史龙的地域/概念时才访问东财接口（带缓存）。
- `pipeline/derive.py`、`pipeline/report_html.py`、`pipeline/fetch_all.py`、`pipeline/analyze.py`：**旧口径（首板∩同日首板、4 板+）存档**，默认不再调用，不要用它们产出正式报告。
- `pipeline/data/`：历史缓存快照。v2 只用到 `concepts_v2_<date>.json`、`regions_v2_<date>.json` 两类补齐缓存。
- `pipeline/requirements.txt`：依赖 `requests`（其余为标准库）。

## 跨技能数据依赖（v2 关键）

v2 本身不抓行情，必须**先**跑过当日封板时间线或梯队看板，才能读到：

| 缓存 | 提供方 | 用途 |
|---|---|---|
| `~/.dsh/skills/lianban-duizhao/pipeline/seal_excel_data/pools_<yyyyMMdd>.json` | 封板时间线 / 梯队看板 | 今日封至收盘池与 `lbc` |
| `~/.dsh/skills/lianban-duizhao/pipeline/kaipan_history.json` | 梯队看板（每日更新至前一交易日） | 2024-01-01 起历史池与 `lb` |
| `~/.dsh/skills/lianban-duizhao/pipeline/section_data.json` | 梯队看板 | 锚点封单比、地域、领涨概念（同源同口径） |

因此执行顺序上历史组合**必须排在梯队看板之后**。

## 恢复与运行

通过根目录 `install.py --with-deps` 恢复共享环境。**输出位置按平台自动分流**（与寻龙看板一致）：

| 平台 | 默认主输出 |
|---|---|
| Windows | `~/Desktop/临时文件/历史组合_<YYYY-MM-DD>.html`（平铺；`DESKTOP_DIR` 可覆盖） |
| macOS / Linux | `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/历史组合_<YYYY-MM-DD>.html` |

Windows 示例：

```powershell
$PY = "$HOME\.dsh\skills\.venv\Scripts\python.exe"
& $PY "$HOME\.dsh\skills\history-combo-derive\pipeline\derive_v2.py" --date 20261211
```

Linux/macOS 用 `.venv/bin/python`，命令相同。参数：

| 参数 | 作用 |
|---|---|
| `--date 20261211` | 目标交易日，必填 |
| `--out <dir>` | 直接指定主输出目录（优先级最高） |
| `--root <dir>` | 归档根目录；显式给出时按 `<年>/<N>月/<日>/` 结构输出（Windows 下也可用） |

正式输出 `历史组合_<YYYY-MM-DD>.html`（日期用 `-`），主输出与 `pipeline/output` 归档必须 SHA-256 一致。同日重跑覆盖同名文件，不追加后缀。

缓存只是历史快照，不代表迁移当天的数据；口径不得擅改。
