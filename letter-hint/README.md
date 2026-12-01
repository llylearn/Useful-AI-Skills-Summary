# letter-hint

## 用途

生成“字母暗示／名称暗示”Excel：把当天上板（触板）股票的股票名按拼音首字母归到 a–z 26 列，
第 1 行 26 字母、第 2 行只数、第 3 行起每列列「个股名称 + 地域」（如 `吉大正元 吉林`）。
附字母只数统计、封至收盘子表、逐股明细与口径说明，共 5 张表。

## 口径（2026-12-01 定版）

- 股票范围 = 当天全部上板股票（涨停池 ∪ 炸板池，含收盘未回封）；另附封至收盘子表。
- 名称整词剔除「科技」「股份」。
- **名称里的拉丁字母不统计**（万科A 只算 `k`、`w`），但展示仍写全名。
- 剩余汉字取拼音首字母，整串转换保留多音字（厦门钨业 → `xmwy`）。
- **同一只股票重复字母只计一次**（香飘飘 `xpp` → p 列只 1 只、统计 p=1）。
- 地域取东财 f128／公司资料省份，缺失显示 `—`，不编造。
- 列内按触板高度降序、名称升序。

## 目录与依赖

```text
letter-hint/
├── SKILL.md                 # 完整口径、样式规格、坑与验收锚点
├── README.md
├── 使用说明.md
├── pipeline/
│   ├── letter_hint.py       # 唯一脚本，样式常量都在里面
│   └── requirements.txt     # requests / pypinyin / openpyxl
└── examples/
    └── 字母暗示_2026-12-01.xlsx
```

## 一键执行

```powershell
Set-Location "$HOME\.dsh\skills\letter-hint\pipeline"
$PY = "$HOME\.dsh\skills\.venv\Scripts\python.exe"
$env:DESKTOP_DIR = "<你的输出目录>"
& $PY letter_hint.py --date 20261201     # 指定交易日
& $PY letter_hint.py                     # 默认今天，非交易日自动回退最近交易日
```

成品：`字母暗示_<YYYY-MM-DD>.xlsx`，输出到 `DESKTOP_DIR` 并在 `pipeline/` 留档，双端 hash 一致。

## 数据来源

1. 封板时间线的 `events_<date>.json`（本目录或同级 `lianban-duizhao/pipeline/seal_excel_data/`）——
   含触板高度与收盘状态，优先复用；
2. 没有缓存时直接取东财 `getTopicZTPool` + `getTopicZBPool`（几秒，不抓分时逐笔）；
3. 地域：`lianban-duizhao/pipeline/stock_extra.json`（同日）优先，缺的走东财 datacenter
   `RPT_F10_BASIC_ORGINFO` 的 `PROVINCE` 并缓存。

最近交易日基线：2026-12-01 上板 103 只（封至收盘 65／未回封 38），「股票-字母」格 325 个。

## 样式

Excel 样式完全由 `letter_hint.py` 的常量决定：统一 `微软雅黑`、表头 14pt/加粗/填充 `#E8F1FB`、
只数行 9pt 斜体 `#6B7280`、个股行 10pt `#111827`、列宽 17、行高 24/18、细边框 `#D9E2EC`、
冻结 `A3`。换机器只要有 Python + openpyxl，产出外观一致，细节见 `SKILL.md`「样式规格」。

仅为公开行情数据整理，不构成投资建议。
