# letter-hint：字母暗示（封板股与炸板股名称首字母 HTML 索引）

当天封至收盘的涨停股与涨停后未回封的炸板股均纳入首字母和组合列；炸板股默认隐藏，可用页头按钮展示/收起。

- 先竖排进 **a–z 单字母列**（只有 1 只也保留，如 `e` 格尔软件）；
- 再追加**任意两字母组合列**（**不区分先后**、按字母序命名：吉大正元 `jdzy` → `dj`/`dy`/`dz`/`jy`/`jz`/`yz`；`sc` 与 `cs` 同一列）；
- **空列不显示，只命中一只股票的组合列也不显示**（如 `xp` 仅香飘飘）。
- **炸板池未回封股票也参与统计**，进入独立「未回封」分组；默认隐藏，按页头按钮显示或收起。页头显示封板/炸板只数。

每列按连板天数分段（高板在上，连板标题统一为红底 `#DC2626`、白字 `#FFF`，只数也为白色），
段内按**封单比**（收盘封单额 ÷ 全天成交额）从大到小；点个股弹窗看今日领涨概念。

产出是**单文件 HTML**：CSS/JS 内联，数据内嵌，双击就能开，不联网。

## 从哪来的

来自汇总包 `Useful-AI-Skills-Summary` 的 `letter-hint` 技能。最初是 Excel（5 张表），
2026-12-01 改为 HTML，只保留原「全部上板」表的版面，排序改为「连板天数 → 封单比」并新增概念弹窗；
2026-12-02 追加两字母组合列、过滤单只组合，把 Windows 输出改到桌面临时文件夹，并将连板分组标题改为红底白字；
同日再按实盘反馈改为**只保留封至收盘**、组合列**不区分先后**（`sc`=`cs`），并新增 `check_letter_browser.py` 浏览器验收。
2026-12-16 纳入炸板未回封股，默认隐藏，页头按钮可展示/收起；F10 概念资料对新增炸板股按需补齐。

## 跑

```powershell
# Windows
Set-Location "$HOME\.dsh\skills\letter-hint\pipeline"
$PY = "$HOME\.dsh\skills\.venv\Scripts\python.exe"
& $PY letter_hint.py                      # 今天（非交易日自动回退）
& $PY letter_hint.py --date 20261202      # 指定交易日
& $PY letter_hint.py --date 20261202 --no-fetch   # 离线重建
& $PY check_letter_browser.py 20261202     # 浏览器验收（溢出/列数/弹窗）
```

```bash
# macOS / Linux
cd "$HOME/.dsh/skills/letter-hint/pipeline"
"$HOME/.dsh/skills/.venv/bin/python" letter_hint.py --date 20261202
```

依赖：Python 3.8+、`requests`、`pypinyin`（`pipeline/requirements.txt`，装在共享 `~/.dsh/skills/.venv`）；
浏览器验收另需 `websocket-client` 与本机 Chrome。

## 跨机使用与样式一致性

复制整个 `letter-hint` 目录后，运行 `python -m pip install -r pipeline/requirements.txt` 即可安装依赖。
HTML 的 CSS/JS 全部由内联常量生成，不依赖原电脑的样式文件；`examples/字母暗示_2026-12-02.html`
是当前脚本对应的完整示例。连板段的 class、红底白字选择器、尺寸及跨机验收规则见 `SKILL.md` 的
「样式规格（跨机复现）」。同日期、同缓存、同脚本生成相同结构和样式，页脚生成时间除外。

## 产物

- 主输出：Windows `~/Desktop/临时文件/字母暗示_<YYYY-MM-DD>.html`（平铺）；
  macOS/Linux `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/` 同名文件
- `pipeline/字母暗示_<YYYY-MM-DD>.html`（留档，双端 hash 一致）
- `pipeline/seal_excel_data/`：`events_*` / `pools_*` / `concepts_*` / `regions_*` 缓存

## 数据

封至收盘池与炸板池均提供股票字段并进入拼音统计；炸板股仅默认隐藏于视图。F10 概念板块按当日涨幅取前二；datacenter 省份。push2 涨幅接口被限流时自动降级为「今日同概念涨停家数」，
chip 显示 `N 家涨停`，下次重跑会自动重试涨幅并升级成 `+x.xx%`。

完整口径、验收锚点与样式规格见 `SKILL.md`。