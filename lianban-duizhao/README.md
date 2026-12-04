# 梯队看板（tidui-kanban）

## 用途

生成 `梯队看板_<YYYY-MM-DD>.html`：只展示今日封至收盘股票的连板梯队，不再生成历史对照组。卡片包含地域、老龙/指引/龙二标签、同首板输赢次数、封单/成交/占比和领涨概念；弹窗展示完整周期，以及赢过/输过对手的名称、地域、行业和今日板位。

## 当前定版（2026-12-04）

- 龙头最高至少 5 连板，且断板前曾达到当日最高；当前未断板不提前计为老龙。
- 指引支持首板×首板、本股二板×龙头首板、本股首板×龙头二板三类关系。
- 龙二要求逐日低龙头一个身位，并在同日断板或追平龙头高度。
- 输赢对手必须同日首板且双方至少二板；先断板者输，后断板或仍延续者赢，同日断板不计输赢。
- 弹窗指引龙头逐条列出名称、周期、地域和行业；输赢对手按对手归组，列出地域、行业和交手周期，今日天梯中的对手另标“今日首板 / 今日N板”。
- 地域与股名同行并右对齐；老龙/指引/龙二共用 18px 标签行，下一行始终显示输赢次数。
- 全部卡片固定 168px 高且同视口等宽，1440/390 均无横向溢出。
- 今日快照：37 只涨停、3 只老龙、34 只指引、3 只龙二；27 只有输赢战绩，累计赢 439 次、输 429 次，涉及 606 个对手；155 只指引龙头的地域、行业全部补齐（322 条指引记录）。

## 目录

- `SKILL.md`：完整触发词、算法、UI 和验收规则。
- `使用说明.md`：安装、每日更新和迁移说明。
- `pipeline/`：抓数、周期与输赢算法、构建、模板、测试和离线 JSON 快照。
- `examples/梯队看板_2026-12-04.html`：当前定版实例。

目录名 `lianban-duizhao` 仅为兼容共享缓存保留；技能 id 是 `tidui-kanban`，触发词为“梯队看板”“今日梯队”“更新梯队看板”“连板天梯看板”。

## 快速运行

```powershell
Set-Location "$HOME\.dsh\skills\lianban-duizhao\pipeline"
$PY = "$HOME\.dsh\skills\.venv\Scripts\python.exe"
$env:DESKTOP_DIR = "<你的输出目录>"
$env:CHROME_BIN = "<你的 Chrome 路径>"
& $PY -m unittest -v test_leader_cycles.py
& $PY build.py
& $PY check.py
& $PY browser_check.py
```

需要新交易日数据时，先更新 `fetch_kaipan.py` 的 `END/CUR_DATE`、`fetch_current.py` 的 `CUR_DATE`、`compare_section.py` 的 `CUR_DATE`，再按 `SKILL.md` 的完整流程抓取。依赖见 `pipeline/requirements.txt`；浏览器验收另需 Chrome/Chromium。

成品主输出与 `pipeline` 留档必须 SHA-256 一致。历史复盘不构成投资建议。
