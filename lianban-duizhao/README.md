# lianban-duizhao

## 用途

生成“对比看板／连板对照看板”：把当前涨停池与历史共同涨停日按连板数逐行对齐，输出单文件 HTML。
采用 Hero 5 张统计卡、对照区大标题/七宫格、共同涨停胶囊、吸顶双栏头、居中板数轴和增强弹窗；
卡片显示名称、地域、输赢、终 N 板、收盘封单额/全天成交额/封单额占成交额比例、领涨概念/历史原因；
共同股用 2px 蓝框标识；点击卡片查看首封、封单、炸板、几天几板与同梯队对手。

## 当前定版（2026-12-01）

- 所有卡片白底；共同股仅用 **2px 蓝框 `#356b9a`**，普通卡片 1px；当前侧 3px 琥珀、历史侧 3px 靛蓝左缘。
- 卡片顺序：名称 → 地域/输赢/终N板 → `封单 金额`、`成交 金额`、`封单/成交 XX.XX%` → 概念/历史原因。
- **卡片不再显示行业 tag**（行业只在弹窗展示），`check.py` 会断言页面不出现 `.tag-industry`。
- 地域蓝 `#e8f1fb/#356b9a`、概念/历史原因橙 `#ffedd5/#c2410c`、行业琥珀 `#fff0d9/#8b5b16`（弹窗）。
- 板数行距 28px；响应式 4/3/2/1 列（1100/900/480px 断点），1440 与 390 均无横向溢出。
- 完整样式真值见 `SKILL.md` 的「样式规格（跨机复现）」；单一真源是 `pipeline/template.html`。
- 2026-12-01 构建可复现：163 卡 / 18 共同卡 / 9 枚终N板 / 163 个封单区块、489 行封单·成交·占比。

## 目录与依赖

`pipeline/` 包含抓数、详情、概念、成交额、比较、构建、Python 自检、Chrome 验收脚本，以及模板、
requirements、README 和离线 JSON 快照。依赖 `requests`、`websocket-client`、`chardet`；
浏览器验收另需 Chrome/Chromium。

历史池 1674 个交易日（2020-01-02 ~ 2026-11-30），当前快照为 2026-12-01；
`examples/对比看板_2026-12-01.html` 为定版外观实例。

## 每日更新

先修改三处日期：`fetch_kaipan.py` 的 `END/CUR_DATE`、`fetch_current.py` 的 `CUR_DATE`、
`compare_section.py` 的 `CUR_DATE`（`build.py` 自动读 `section_data.json`），再依次执行：

```powershell
Set-Location "$HOME\.dsh\skills\lianban-duizhao\pipeline"
$PY = "$HOME\.dsh\skills\.venv\Scripts\python.exe"
$env:DESKTOP_DIR = "<你的输出目录>"
$env:CHROME_BIN   = "<你的 Chrome 路径>"
& $PY fetch_kaipan.py
& $PY fetch_current.py
& $PY compare_section.py          # 提示缺详情时先 fetch_kaipan_detail.py "<对照日>"
& $PY fetch_concepts.py
& $PY fetch_turnover.py
& $PY compare_section.py
& $PY build.py
& $PY check.py
& $PY browser_check.py
```

## 数据源与限流兜底

- 当前池：东财 `getTopicZTPool`（必须校验 `qdate`，旧日期会静默回当前日）；历史池：开盘啦。
- 东财 push2 全族限流时（`clist`/`stock/get` 都 `RemoteDisconnected`）：
  - 概念改走 `fetch_concepts.py` 的 `emweb` 分支：F10「所属板块」`IS_PRECISE=1` + `push2his ulist`
    查 `90.BKxxxx` 当日涨幅，按涨幅取前二；
  - 地域/行业用 `fill_profile_dc.py` 走 datacenter `RPT_F10_BASIC_ORGINFO` 的 `PROVINCE`/`EM2016` 兜底。
- 接口无数据、限流或字段缺失时如实留空并写进页脚，不能伪造概念、地域、行业或封单。

成品为 `对比看板_<YYYY-MM-DD>.html`，桌面与项目归档必须哈希一致。历史复盘不构成投资建议。
