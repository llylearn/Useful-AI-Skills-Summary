# zt-timeline-excel · 封板时间线（每日复盘 Excel）

一句话：把当日所有碰过涨停的股票按板位排成分钟时间线，并追加「最高板联动」第二张表。

## 产出

`~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/封板时间线_<YYYY-MM-DD>.xlsx`，4 张 sheet：

1. **封板时间线** — 行=股票（名称+行业）、地域、结果；列=事件分钟；格子填 `封板 / 回封 / 炸板 / 漏单 / 大漏单`；按连板降序，炸板股置底。
2. **龙头联动**（2026-12-08 新增，2026-12-09 由「最高板联动」改名并加老龙；同日再加龙头翻绿/跌停锚点）— 盯今日龙头、老龙、最近历史高标，锚点后 **2 分钟**窗口：
   - 今日龙头按「今日冲击板位」算：封住的用东财 `lbc`；炸板收绿的用「昨日涨停池 lbc + 1」。龙头当天炸板时它仍是锚点，不会被次高板顶掉；全天没炸板就保留空块并注明。
   - **翻绿/跌停锚点（所有锚点股：今日龙头、老龙、历史高标）**：翻绿 = 最后一次由红转绿（跌破昨收，首次翻绿另注）；跌停 = 分钟末首次到跌停价（昨收 ×(1−幅度档)，幅度档优先由涨停价 ÷ 昨收反推，缺涨停价按代码板块规则兜底 5/10/20/30%）。锚点后 2 分钟内统计谁**炸板**、谁**骤跌 ≥3%**（标注随后是否炸板）；全天未翻绿/未到跌停价写注明行不出表。
   - 老龙是固定名单（`zt_linkage.OLD_DRAGONS`，2026-12-09：九阳股份 002242、华胜天成 600410），与历史高标一样以「翻红」为锚点。
   - 每个翻红锚点输出概况行 + 窗口内计数 + 一张按时间排序的联动表：`上板 / 封板|回封`、`骤拉 +X% → 上板`、`转绿 → 炸板`。
   - 历史高标 = 最近 10 个交易日连板最高、且今日不在涨停池的股票；「翻红」取最后一次由绿转红（首次翻红另注）。
   - 窗口外才发生的上板/炸板，单独放在灰色「备查」行，不混进表格计数。
3. **分时背离** — 炸板/大漏单（资金流出）与封板/回封（资金流入）的全局最优配对，每只上涨股只归给时间最近的下跌股。
4. **地域分布** — 连板天数 × 省/市 的分布矩阵，表头带 `封N 炸M` 计数。

## 运行

```bash
python3 scripts/zt_timeline_excel.py            # 默认今天；非交易日自动退出，不生成假文件
python3 scripts/zt_timeline_excel.py 20261208   # 指定交易日（历史日分时走新浪）

# 盘前或收盘后重跑上一交易日：让它走腾讯实时通道，避免新浪历史分钟线与 live 版有差异
ZT_LIVE_DATE=20261208 python3 scripts/zt_timeline_excel.py 20261208
```

本机布局：`scripts/*.py` 放到 `~/.hermes/scripts/`；`SKILL.md` 放到
`~/.hermes/skills/research/zt-timeline-excel/SKILL.md`；`test_linkage.py`、`parse_region_asserts.py`
放到该技能目录的 `scripts/` 下；`post_close_update.py` 由 cron（每天 17:00）调用，串起情绪看板与封板时间线。

## 测试

```bash
python3 scripts/test_linkage.py           # 28 条联动口径断言：解析/红绿穿越/2 分钟窗口含午休/骤拉/骤跌/涨停幅度档/跌停锚点/翻绿取最后一次/历史高标
python3 scripts/parse_region_asserts.py   # 38 条地域解析断言（历史踩过的坑）
```

两条都必须 `failures: 0`。`test_linkage.py` 会自动在脚本同目录或 `~/.hermes/scripts/` 找
`zt_linkage.py`，汇总包布局和本机布局都能直接跑。

## 数据源

- 涨停池 / 炸板池：东财 `push2ex.eastmoney.com/getTopicZTPool`、`getTopicZBPool`
- 当日分时：腾讯 `ifzq.gtimg.cn/appstock/app/minute/query`；历史日回退新浪 1 分钟 K
- 地域：东财 F10 `RPT_F10_BASIC_ORGINFO` 的注册地址（非办公地址）
- 历史高标：最近 10 个交易日东财涨停池（取到的池子缓存在 `~/.hermes/scripts/.zt_pool_cache.json`，避免接口抖动把「昨日池」换成更早一天）

## 必须本地化

- 输出根目录写死为 `~/Documents/A/大A/每日复盘`（`main()` 末尾），换机要改。
- `post_close_update.py` 含本机情绪看板服务 `127.0.0.1:8080` 和 launchd plist 路径，迁移时按目标机重写。
- 依赖：Python 3.8+、openpyxl；抓实时数据需要网络。

## 与 seal-timeline 的关系

本仓库 `lianban-duizhao/pipeline/` 下另有 `build_seal_excel.py`（四表：封板时间线/事件明细/逐股校验/口径说明），
`fupan-a-share` 调用的 `seal-timeline` 指向那一套。本目录是 Hermes 每日 cron 使用的三表版 + 最高板联动，
**两者文件名相同但 sheet 结构不同，不要混用**。
