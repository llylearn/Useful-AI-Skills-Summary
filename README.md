# Useful AI Skills Summary

整理日期：2026-11-11（2026-12-29 更新）。此包汇总当前使用的 **14 个 Skill 目录**，每个技能都有独立目录、完整 `SKILL.md`、中文 `README.md`，以及运行所需的脚本、模板、依赖清单或离线数据。

## 技能总览

| 技能目录 | 用途与触发示例 | 运行依赖 |
|---|---|---|
| `dsh-tui-guide` | 查询 dsh-tui 用法、配置、主题、迁移、CLI、VS Code 等 | 无第三方依赖；含中英文手册 |
| `explain-code` | “讲解代码”“逐句解释这个文件”，以前端转后端视角讲代码 | 无 |
| `smart-sensing-youth-post` | “青年突击队推文”“智能感知项目宣传稿” | 无；事实不足时标【待补充】 |
| `weekly-report` | 提供工作记录并要求“生成个人周报” | 无；仅明确要求时写 TXT |
| `market-analysis` | **“市场分析”**，默认聚焦科技、能源相关行业/主业，主板非ST、总市值≤1000亿元、近5年复权分位≤25%，输出单文件 HTML | Python 3.9+ 标准库；最新行情需网络（腾讯前复权日线接口） |
| `history-combo-derive` | **“历史组合”“组合看板”**，以今日首/二/三板为锚点，找近两年同身位历史日与走出 ≥5 连板的龙（顺序 三板组→二板组→首板组，**首板在最下面**）；含“被锚点股推最多的龙 TOP3” | Python 3.8+、requests；依赖 `tidui-kanban` 的 `kaipan_history.json` 与当日 `section_data.json` |
| `lianban-duizhao` | 技能 id 为 **`tidui-kanban`**；“梯队看板”“今日梯队”，只保留今日梯队，含老龙/指引/龙二及周期弹窗 | Python 3.8+、requests、websocket-client、chardet、openpyxl；最新数据需网络，验收需 Chrome |
| `letter-hint` | “字母暗示”“名称暗示”，封板与炸板股按拼音首字母和两字母组合归类，炸板默认隐藏、可切换显示；个股带**暗示数**（命中各列股票只数之和，不是命中列数）+ 页头 **暗示数 TOP5** | Python 3.8+、requests、pypinyin、websocket-client；最新数据需网络，验收需 Chrome |
| `fupan-a-share` | **“复盘A股”**，串行生成封板时间线 Excel，以及字母暗示、梯队看板、寻龙看板、历史组合（组合看板）、概念压制五份 HTML | 编排技能；依赖 `seal-timeline`、`letter-hint`、`tidui-kanban`、`xunlong-kanban`、`history-combo-derive`、`concept-suppress` |
| `promotion-predict` | **“晋级推测”**，盘前用四份复盘文件 + A股抱团/美股最近交易日/日韩开市推演下一交易日连板晋级；HTML 先结果→再个股→最后总结（推测思路）；强制辨别美股日韩最新交易日；外盘权重 美股 5 > 韩国 3 > 日本 2 | Python 3.8+ 标准库；浏览器自检需 Chrome + websocket-client；与 `fupan-a-share` 关联 |
| `xunlong-kanban` | **“寻龙看板”**，主板非 ST、首板后横盘、自身 250 日低位，输出单文件 HTML | Python 3.8+、requests；依赖 `tidui-kanban` 的 `kaipan_history.json`；最新数据需网络 |
| `seal-timeline` | **“封板时间线”**，分钟末确认的触板 Excel，五表含「龙头联动」「地域分类」「相似代码」；老龙为九阳股份、东方海洋 | Python 3.8+、requests、openpyxl；实时数据需网络 |
| `zt-timeline-excel` | **“更新封板时间线”**，Hermes cron 版涨停/炸板/漏单分钟矩阵与龙头联动 | Python 3.8+、openpyxl；实时数据需网络 |
| `concept-suppress` | **“概念压制”**，按当天连板天梯的「最全概念」分列（同概念 ≥2 只才保留，1 只剔除），样式参考字母暗示；按个股点出**未被压制的概念** | Python 3.8+、websocket-client（仅浏览器验收）；依赖 `tidui-kanban` 的 `section_data.json` 与 `stock_extra.json` |

### 2026-12-29 更新

- **`letter-hint`（字母暗示）新增「暗示数」与 TOP5**：`暗示数` = 该股命中的每一列（单字母列 + 保留的两字母组合列）的**股票只数之和**（列只数含封板 + 炸板、含该股自身；**不是命中列数**，例：z 列有 15 只即计 15）。个股行名旁 `.hs` 徽标、页头固定 `.top5` 面板「暗示数 TOP5（并列照列）」、弹窗新增「暗示数 / 命中列数 / 命中列（列名·该列只数）」、payload 增 `hints`/`hits`，终端打印 TOP5；`check_letter_browser.py` 增补对应断言。2026-12-29 基线：吉大正元 88、华新精科 87、永信至诚 85、中科金财 84、中新赛克 82 / 彩虹集团 82（并列第 5）。
- **`concept-suppress`（概念压制）新增「未被压制」**：对每只股票、每个保留概念列（≥2 只）判断——该股连板数等于该概念最高板（**并列最高不算被压制**）→ 该概念对它未被压制；同概念存在更高板 → 被压制。页头下方固定 `.freebox` 面板，按个股点出有 ≥1 个未被压制概念的股票及具体概念；每列最高板组标「未压制」；弹窗新增「未被压制概念 / 被压制概念」数字与绿色 `.chip.free`；payload 增 `free`/`nsup`；`check_concept_browser.py` 增补校验；页脚补「不构成投资建议」。2026-12-29 基线：60/60 只都有未被压制概念，共 552 个（股票,概念）对。
- **`history-combo-derive`（历史组合）**：
  - 三组顺序改为 **一、三板组 → 二、二板组 → 三、首板组**（**首板组在最下面**；`SECTION_ORDER=(3,2,1)`，序号按位置重编，终端打印顺序同步）；`browser_check_v2.py` 增补顺序断言。
  - 统计卡下方新增「**被锚点股推最多的龙 · TOP3**」`.push` 面板：同一只龙被多少只**不同今日锚点股**的历史同身位行列出来（按锚点股去重；**不是**总出现次数），按只数降序、dense rank 前 3 名、并列照列，含连板标签、锚点股只数、今日 N 板红标、地域与概念后缀。2026-12-29 基线：二六三 11 只；山子高科 / 睿能科技 / 维海德 各 8 只；山东玻纤 / 日上集团 各 7 只。
- **`fupan-a-share`（复盘A股）**：`SKILL.md` 同步上述三项口径（字母暗示暗示数 + TOP5、概念压制未被压制、历史组合顺序 + TOP3）。
- **`promotion-predict`（晋级推测）**：同步 2026-12-28 的 v0.2.0 口径（外盘权重 **美股 5 > 韩国 3 > 日本 2**、盘前时点规则、澄清公告「砍逻辑 vs 割分支」分级、`outer_weights` 字段 / 权重条 / 徽标 / 校验）；新增样例 `examples/晋级推测_2026-12-28.html/.json`（数据基准 12-25）与 `examples/晋级推测_2026-12-30.html/.json`（数据基准 12-29 收盘，盘后草稿：核心 3 / 条件 14 / 回避 6，个股卡 23 只，推测思路 6 步，外盘权重 5:3:2）；`SKILL.md` 新增 2026-12-30 基线；同步 `README.md`、`使用说明.md`、`pipeline/render_promo.py`、`pipeline/check_promo.py`、`pipeline/check_promo_browser.py` 与 12-25 样例的 v0.2.0 重渲染版。
- **`weekly-report`**：同步本地 v2.3.1 口径（`SKILL.md`、`使用说明.md`）：一级标题为本周日期范围、二级标题 `## 前端` / `## 后端`、正文按【已上线】/【开发中】编号，不设项目标题。
- **`lianban-duizhao`**：同步 `pipeline/fetch_concepts.py`（本地 12-25 版本）；`fetch_kaipan.py` / `fetch_current.py` / `compare_section.py` 的日期配置更新为当前快照 2026-12-29（`END` 为前一交易日 2026-12-28）。离线数据缓存（`kaipan_history.json`、`current_pool.json`、`section_data.json`、`stock_extra.json`、`turnover_amount.json`）保持原快照，不随日期同步。
- 重新生成 `SHA256SUMS` 并运行 `verify_package.py` 通过。

### 2026-12-25 更新

- **新增 `promotion-predict`（晋级推测）技能**：盘前/复盘后推演下一 A 股交易日连板天梯晋级。以当日四份复盘文件（`历史组合`、`字母暗示`、`概念压制`、`封板时间线`）为底稿，叠加最近 A 股抱团行为、美股最近交易日、日经/韩国开市与 A 股流动性，输出 `晋级推测_<目标日>.html`。
  - **版式硬性规定：先给结果（`#results`）→ 再个股分析（`#stocks`）→ 最后总结·推测思路（`#summary`）**；推测思路必须放在最后并完整展开（6 步推导链：文件底稿 → 日期辨别 → 外围映射 → 抱团判断 → 个股打分 → 验证与失效），并含外围日历核对、四张映射卡、打分表、验证点、风险、来源。
  - **日期辨别必做**：美股/日韩可能不是目标日最新交易日（周末、节假日、提前收市、数据源滞后）；必须标注实际交易日与开市/休市状态，旧数据降权；不得把休市市场的上一交易日收盘写成“今日开盘/最新收盘”。2026-12-25 实例：美股 12-24 提前收市、12-25 休市；韩国圣诞休市；日经 12-25 开盘 -0.2%；港股休市、沪深港通暂停。
  - 打分维度：封单强度 25 / 板位空间 15 / 主线地位 20 / 股性 15 / 外围催化 15 / 风险折价 -0~15；分档核心（≥55%）/ 条件（40–50%）/ 回避（≤35%）；概率仅用于排序，页脚保留“不构成投资建议”。
  - 新增 `pipeline/render_promo.py`、`pipeline/check_promo.py`（结构/顺序/卡片/无外部资源/来源数自检）、`pipeline/check_promo_browser.py`（1440/390 无横向溢出、顺序、卡片数、导航锚点）；样例 `examples/晋级推测_2026-12-25.html` 与 `.json`。
  - 2026-12-25 基线：数据基准 12-24 收盘，封至收盘 63 只（3板1 / 2板7 / 首板55），最高 3 板；核心 4（广东鸿图、恒宝股份、天融信、秦川机床），条件 11，回避 7，个股卡 22 只，推测思路 6 步。
- **`fupan-a-share` 关联 `promotion-predict`**：复盘A股六件套完成后，下一交易日盘前可触发「晋级推测」，直接复用当日四份产出；晋级推测不计入六件套、不改变六份产出与日期口径。`fupan-a-share` 的 `SKILL.md`、`README.md`、`使用说明.md` 同步。
- `verify_package.py` 的 `EXPECTED` 增至 14 个技能，新增 `promotion-predict` 必需资产与“pipeline 内不得残留生成的晋级推测 HTML”检查；重新生成 `SHA256SUMS` 并校验通过。

### 2026-12-24 更新

- **“复盘A股”升级为六件套**：`concept-suppress`（概念压制）正式并入第 6 项，与封板时间线、字母暗示、梯队看板、寻龙看板、历史组合使用同一个目标交易日；执行顺序固定为 封板时间线 → 字母暗示 → 梯队看板 → 寻龙看板 → 历史组合 → 概念压制。`fupan-a-share` 的 `SKILL.md`、`README.md`、`使用说明.md` 全部同步，并修正历史组合验收口径。
- **`xunlong-kanban` 升级至 0.14.0**：新增「启动」Tab（今日涨停的同批单板股，板后无需至少 5 日）；个股弹窗新增「全部概念」（东财 F10 + 同花顺 + 大智慧三源合并归一）与「最新季度总结」；“未破中位”口径改为中位价 =（涨停日开盘 + 收盘）÷ 2，且涨停后至目标日收盘价与开盘价均不得低于中位价；历史回补时 K 线自动截断到目标日；输出按平台分流。同步 `SKILL.md`、`README.md`、`CHANGELOG.md`、`pipeline/xunlong.py`。
- **`history-combo-derive`**：同步 `pipeline/derive_v2.py`（移动端表格与蓝色隔断行样式修复）、`pipeline/derive.py`、`pipeline/check.py`（当前日固定取东财 `lbc` 并剔除北交所）；新增 `pipeline/browser_check_v2.py` 浏览器验收脚本。
- **`lianban-duizhao`（梯队看板 / 封板时间线共用流水线）**：同步 `build_seal_excel.py` 的停牌股剔除逻辑与 `fetch_current.py` 的停牌股剔除、`total` 口径；`fetch_kaipan.py` / `fetch_current.py` / `compare_section.py` 的日期配置更新为当前快照 2026-12-24（`END` 为前一交易日 2026-12-23）。
- **`concept-suppress`** 的 `SKILL.md` 同步“复盘A股第 6 项”的编排说明。
- 重新生成 `SHA256SUMS` 并运行 `verify_package.py` 通过。

### 2026-12-21 更新

- **`seal-timeline` 新增第四张表「相似代码」（工作簿由四张变五张）**：
  - 连板天梯取今日**封至收盘**涨停股；相似代码 = **代码后三位数字排序后相同的三位数**（`113` 列含 113、131、311，相同数字、不同顺序算一列）。
  - 矩阵布局：第 1 行为相似代码列（A1 = `连板＼相似代码`，按列内最高板降序、只数降序、相似代码升序），行按连板天数从高到低（连板数高的在上），每个层级前一行**整行中蓝色**（`4472C4`）隔开，**不同列之间插蓝色分隔列**；同列同层多只换行堆叠，A 列写该层只数；**只列 ≥2 只的相似代码**，未成组的写入表末「未入组」；冻结 `B2`。
  - `lianban-duizhao/pipeline/build_seal_excel.py` 新增 `code_similar_groups()` / `write_code_similar_sheet()`；`check_seal_excel.py` 扩为五表并逐列复核（列名集合与顺序、蓝色分隔列、层级行、每列每层名单与只数、只含封至收盘、无重复）；口径说明新增「相似代码」行。
  - 12-21 基线：封至收盘 86 只 → 相似代码 **11 列**、覆盖 23 只、未入组 0；两池并集 117 只、事件 240（上板 161 / 炸板 75 / 大漏单 4）。
- **`tidui-kanban`（梯队看板）弹窗「领涨概念」改为三源合并全量**：
  - `fetch_concepts.py` 新增 `concepts_all`：**东财 F10 所属概念 + 同花顺概念题材**（`basic.10jqka.com.cn/{code}/concept.html` 的 `gnName`）**+ 大智慧概念板块**（`mnews.gw.com.cn/.../f10/gntc.json` 的 `bklist`，只取 `bkcode` 993/994）合并去重；卡片仍只用前二（`concepts`）。
  - 名称归一 `normalize_concept()`：去末尾「概念」、全角括号转半角、别名合并（华为鸿蒙→鸿蒙、DRG→DRG/DIP、阿里→阿里巴巴、操作系统→国产操作系统、央企改革/央企国企改革→央国企改革、AI应用(智能体)→AI智能体），括号变体按基名去重；**东财名同样归一**，避免「华为概念/华为」「DeepSeek概念/DeepSeek」跨股票被拆成两列。
  - 排序：卡片前二在最前，其余按今日同概念涨停家数降序（板块涨幅接口可用时东财概念按当日涨幅）；`board_gains()` 在 `ulist`/`push2his` 全断连时**探测一次即返回**，不再逐板块重试卡住；`ulist` 板块键统一 `str(int(code))`（否则带前导零匹配不上）。
  - 前端：`compare_section.py` 输出 `concepts_all`（东财概念为空时 `tags` 也回退到它）、`build.py` 写入 `DETAIL`、`template.html` 新增「领涨概念（全量）N 个」区块（chip 可滚动、前二描边高亮、无概念隐藏），弹窗标签行不再只放前二概念。
  - 验收：`check.py` 增加全量概念一致性/超集/无重复/区块默认隐藏 + 太极股份「网约车、无人驾驶」锚点；`browser_check.py` 增加 chip 数 = payload、前二高亮、标签行不再放前二概念。12-21 基线：86 只、530 个唯一概念、全量 2317 条（此前仅东财约 1017 条）。
- **新增 `concept-suppress`（概念压制）技能**：按当天连板天梯的「最全概念」分列，**同一概念 ≥2 只股票才保留、只有 1 只的概念整列剔除**；列头 `概念 · N 只 · 最高 X板`，列内按连板天数分组（高板在上）、组内按封单比降序；弹窗展示该股全部概念（chip 标「N 只」，≥2 只高亮）。输出 `概念压制_<YYYY-MM-DD>.html`（Windows 平铺 `~/Desktop/临时文件`，macOS/Linux 归档 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`，留档本技能 `pipeline/`），样式参考字母暗示。含 `check_concept_browser.py` 浏览器验收。12-21 基线：天梯 86 只、概念 530 个 → 保留 **333 列**、剔除单只概念 197 个、覆盖 86/86，最大列「人工智能」46 只。
- `fupan-a-share` 同步：封板时间线按五表执行（含「相似代码」）；梯队看板弹窗为全量概念；当时概念压制作为可选产出，**2026-12-24 起已并入复盘A股第 6 项**。

### 2026-12-16 更新

- **`market-analysis`（市场分析）**：默认只纳入科技、能源相关行业/主业（其他行业本期暂不纳入，可按主业认定或由用户明确要求放开全行业）；历史低位阈值由五年复权区间分位 ≤20% 调整为 ≤25%，`price_gate.py` 同步改为 25% 判定；12-15 样本基线重算为 39 只中 20 只通过、19 只超线。
- **`letter-hint`** 纳入封至收盘股与涨停后炸板股；炸板股默认隐藏，页头按钮可展示/收起；浏览器验收检查双态与炸板弹窗。
- **DSH `seal-timeline`** 老龙名单更新为九阳股份（002242）与东方海洋（002086）；汇总包新增该技能手册、联动实现、工作簿生成/验收脚本及名单回归测试。
- `fupan-a-share` 的字母暗示步骤同步为封板股默认显示、炸板股可切换显示。

### 2026-12-11 更新

- **`history-combo-derive` 改为 v2 口径（重大变更，旧口径作废）**：锚点由「今日首板 ∩ 历史同日首板重合」改为**今日首板/二板/三板票各自的历史同身位日**；龙由「同日首板梯队 4 板+」改为**当天同身位（N 板）或低一个身位（N-1 板）中走出 ≥5 连板**的股票；历史源由同花顺（约一年）改为开盘啦 `kaipan_history.json`（2024-01-01 起）。
- 产物结构：首/二/三板**三张表、每张三列**（今日锚点股 / 历史同身位日 / 走出 ≥5 连板的龙）。龙的连板天数直接写进 tag：`名称·同N板→最高连板`；锚点股自身开出的龙加金框「本股」。
- 信息补充：锚点股格内含**封单比**（封单额/成交额，与梯队看板同源）与**今日领涨概念前二**；**所有个股**（锚点 + 历史龙）标注**所属地域**与今日领涨概念；龙若今日也在涨停池，tag 内追加红底「今日N板」标。
- 版式：锚点股之间插入蓝色隔断行（`#4472C4`）；名称与地域同行左右分列（间隔 12px）；概念 chip 用 flex 间隔 6px；表头 `nowrap` 不换行；列宽 30% / 12% / 58%。精确数值见该技能 `SKILL.md`「样式规格」节——**改样式必须同步那张表**，其他设备据此可复现一致外观。
- 新增样例 `history-combo-derive/examples/历史组合_2026-12-11.html` 供跨设备比对。
- **输出位置按平台分流**：历史组合与寻龙看板一致——Windows 平铺 `~/Desktop/临时文件`（`DESKTOP_DIR` 可覆盖），macOS/Linux 归档 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`；`--out` 直接指定目录、`--root` 指定归档根。
- `fupan-a-share` 第 5 项执行命令改为 `derive_v2.py`（不传 `--out`，按平台自动落位），依赖与验收同步；`verify_package.py` 的必需资产清单加入 `pipeline/derive_v2.py` 与样例 HTML。

### 2026-12-10 更新

- **「复盘A股」升级为五件套**：在封板时间线、字母暗示、梯队看板、寻龙看板之后，新增第 5 项 `history-combo-derive`（历史组合，即「组合看板」），产出 `历史组合_<日期>.html`，与其余四项使用同一目标交易日。
- 执行顺序固定为 封板时间线 → 字母暗示 → 梯队看板 → 寻龙看板 → 历史组合。历史组合只依赖当日东财涨停池与同花顺历史、不依赖前四项缓存，且同花顺当日池傍晚才更新，所以排最后。
- 历史组合的验收要求并入复盘入口：今日首板数 = 东财 `lbc==1` 只数、页面只有一张四列表（当前首板组合 / 历史共同首板日 / 同梯队历史龙头 / 龙头最高连板）、主组合 / 最近重演 / 反例 / 组合内标记齐全、1440 与 390 无横向溢出、无外部资源依赖。
- `fupan-a-share` 的 `SKILL.md`、`README.md`、`使用说明.md` 三件全部同步；`history-combo-derive/SKILL.md` 增加「别名＝组合看板、被复盘A股编排为第 5 项」的交叉说明。

### 2026-12-09 更新

- 第二张表由「最高板联动」改名 **「龙头联动」**：今日龙头（最高板）炸板后、以及老龙 / 最近历史高标翻红后 2 分钟内的联动。
- 新增老龙名单 `九阳股份 002242`、`华胜天成 600410`（`zt_linkage.OLD_DRAGONS`，用户指定）。
- **龙头联动再加「翻绿 / 跌停」锚点（覆盖今日龙头、老龙、历史高标）**：最后一次由红转绿、或分钟末首次到跌停价（跌停价 = 昨收 ×(1−幅度档)，幅度档优先由涨停价 ÷ 昨收反推，缺涨停价按代码板块规则兜底 5/10/20/30%）后 2 分钟内，统计谁炸板、谁骤跌 ≥3%（标注随后是否炸板）；全天未翻绿/未跌停写注明行不出表。`test_linkage.py` 扩至 28 条断言。
- 翻红类段落统一成一张按时间排序的联动表（`上板 / 骤拉 / 转绿` 类型列），窗口外事件仍进「备查」行。
- zt-timeline-excel「地域分布」改为**省级矩阵**（与 DSH 封板时间线新「地域分类」同口径）：去掉市/区级小地域（广西南宁→广西），顶行省份列按最高板/只数降序，连板层级间加整行蓝色间隔行，空层级跳过。
- 昨日涨停池加本地缓存（`~/.hermes/scripts/.zt_pool_cache.json`），避免接口抖动把「昨日池」换成更早一天；新增 `ZT_LIVE_DATE` 环境变量，盘前/收盘后可重跑上一交易日且仍走实时通道。

### 2026-12-08 更新

- 新增 `zt-timeline-excel`（封板时间线）：Hermes 每日 cron 使用的三表版 Excel，新增第二张表「最高板联动」。
- 联动表口径：今日最高板按「今日冲击板位」算（封住用 `lbc`，炸板股用昨日 `lbc+1`），所以最高板当天炸板仍是锚点；没炸板则留空块注明。历史高标取最近 10 个交易日连板最高且今日不在涨停池的股票，以「最后一次由绿转红」为翻红锚点。
- 锚点后 2 分钟窗口：① 上板；② 骤拉 ≥3% 且上板；③ 由红转绿且炸板。窗口外的事件放灰色「备查」行。
- 新增 `scripts/zt_linkage.py`（分析模块）、`scripts/test_linkage.py`（13 条断言）；`post_close_update.py` 的最高板汇总改为取首行真最高板。

### 2026-12-05 更新

- 新增 `xunlong-kanban`（寻龙看板）：主板非 ST、最近 5 个完整交易周、首板后 5-23 日横盘、首板前低波、自身 250 日分位 ≤30%，输出单文件 HTML。
- 只产出 HTML，不再生成 CSV / Excel。
- 依赖 `tidui-kanban` 的 `pipeline/kaipan_history.json`；最新数据需网络。

### 2026-12-04 更新

- 原对比看板已更名为 **梯队看板**，技能 id 改为 `tidui-kanban`；目录名 `lianban-duizhao` 仅为共享缓存兼容保留。
- 页面只保留今日梯队；新增至少 5 板老龙、三类指引、逐日低一个身位的龙二，以及双方周期弹窗。
- 地域与股名同行右对齐；老龙/指引/龙二共用固定标签行，空标签也保留；全部卡片尺寸统一。
- 新增 `leader_cycles.py`、11 项算法测试和 `examples/梯队看板_2026-12-04.html`。
- 新增 `fupan-a-share` 编排技能。当时 `seal-timeline` 子技能不在本汇总包内，后续已补齐，复盘A股所需子技能现已齐全。

## 目录约定

```text
Useful-AI-Skills-Summary/
├── README.md
├── install.py                 # 直接扫描各一级技能目录
├── verify_package.py          # 结构、语法、JSON、隐私路径和 SHA-256 校验
├── SHA256SUMS
├── dsh-tui-guide/
├── explain-code/
├── smart-sensing-youth-post/
├── weekly-report/
├── market-analysis/          # 市场分析（科技/能源优先，五年复权分位≤25%）
├── history-combo-derive/
├── lianban-duizhao/           # SKILL.md 内 name: tidui-kanban
├── letter-hint/
├── xunlong-kanban/           # SKILL.md 内 name: xunlong-kanban
├── concept-suppress/         # 概念压制（概念 × 连板天梯，≥2 只才成列）
├── promotion-predict/        # 晋级推测（盘前推演下一交易日连板晋级；与复盘A股关联）
├── zt-timeline-excel/        # 每日封板时间线（Hermes cron 用三表版）
└── fupan-a-share/
```

每个技能根目录都应有 `SKILL.md` 和 `README.md`。A 股技能的脚本与数据位于各自 `pipeline/`（`zt-timeline-excel` 沿用 Hermes 布局，脚本在 `scripts/`）；`fupan-a-share` 是编排入口，不复制子技能流水线。

## 迁移与安装

1. 将整个文件夹复制到新机器，阅读根目录和各技能 README。
2. 确认 Python 3.8+，在本目录执行：

```powershell
# 预览，不写文件
python install.py --with-deps --dry-run

# 安装到默认 ~/.dsh/skills，并创建共享虚拟环境、安装依赖
python install.py --with-deps
```

若 Windows 安装了 `py` 启动器，也可用 `py -3 install.py --with-deps`。可用 `--target <目录>` 改安装位置。同名技能默认跳过；只有明确要合并覆盖时才加 `--force`，目标目录中的额外文件不会被删除。 `install.py` 不会安装 Hermes 侧的 `zt-timeline-excel`（按第 6 步手工放置）。

3. 重新扫描技能或新开 DSH 会话，用 `/skills` 确认。
4. 在目标机重新创建依赖环境；不要复制原机 `.venv`。
5. 使用“复盘A股”前，确认六个子技能（含 `seal-timeline`）均已安装并验证；使用“晋级推测”前，确认 `promotion-predict` 已安装，并能读取当日复盘四份产出（`历史组合`、`字母暗示`、`概念压制`、`封板时间线`）。
6. `zt-timeline-excel` 是 Hermes 侧技能：把 `scripts/*.py` 放到 `~/.hermes/scripts/`，`SKILL.md` 放到 `~/.hermes/skills/research/zt-timeline-excel/`，两个断言脚本放到该技能目录的 `scripts/` 下。

## 必须重新本地化

- **输出路径（按平台分流）**：Windows 平铺到 `~/Desktop/临时文件`（`DESKTOP_DIR` 或 `--out` 可覆盖）；macOS/Linux 归档到 `~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/`（`REVIEW_DIR` 可覆盖复盘根目录，或 `--out` 指定固定目录）。不要照抄其他电脑路径。
- **Python**：Windows 虚拟环境解释器为 `~/.dsh/skills/.venv/Scripts/python.exe`，Linux/macOS 为 `.venv/bin/python`。
- **Chrome**：浏览器验收前安装 Chrome/Chromium，并将 `CHROME_BIN` 指向实际程序；不要默认添加 `--no-sandbox`。
- **交易日**：`lianban-duizhao` 每日使用前更新 `fetch_kaipan.py` 的 `END/CUR_DATE`、`fetch_current.py` 的 `CUR_DATE`、`compare_section.py` 的 `CUR_DATE`。`END` 是前一交易日。
- **dsh-tui 手册**：新版本软件以目标机自带手册为准，本包是 2026-11-11 的参考快照。
- **Hermes 路径**：`zt-timeline-excel` 的输出根目录写死为 `~/Documents/A/大A/每日复盘`；`post_close_update.py` 还含 `127.0.0.1:8080` 情绪看板和 launchd plist 路径，迁移时一并改。

## 校验与安全恢复

```powershell
# 只读完整性检查
python verify_package.py

# 梯队看板算法回归测试（不产生报告）
& "$HOME\.dsh\skills\.venv\Scripts\python.exe" -m unittest -v test_leader_cycles.py

# 封板时间线联动口径断言（不联网）
python3 zt-timeline-excel/scripts/test_linkage.py   # failures: 0

# 晋级推测结构自检与浏览器自检（样例）
python3 promotion-predict/pipeline/check_promo.py --date 2026-12-25
python3 promotion-predict/pipeline/check_promo_browser.py --date 2026-12-25

# 有完整缓存时可运行 build.py、check.py、browser_check.py；
# 运行前把输出目录指向临时验收目录（Windows 用 DESKTOP_DIR 或 --out；macOS/Linux 用 --out），避免覆盖正式报告。
```

若有意修改了包内文件，先确认修改正确，再运行 `python verify_package.py --write-manifest` 重建哈希清单，随后再运行一次只读校验。

## 保留与排除

保留当前生效的技能定义、最新梯队规则、算法测试、脚本、模板、中英文手册、离线 JSON 数据和迁移说明。排除 `.venv`、`__pycache__`、`.pyc`、Chrome profile、浏览器历史／登录数据、生成的旧 HTML 报告及凭据；`examples/` 中的定版实例例外。

A 股缓存只是历史快照，不代表迁移当天的数据；报告仅用于历史复盘，不构成投资建议。
