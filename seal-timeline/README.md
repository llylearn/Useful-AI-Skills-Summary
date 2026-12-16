# seal-timeline · 封板时间线 Excel

此目录保存 DSH `seal-timeline` 技能手册。Excel 实现复用同一汇总包中的 `lianban-duizhao/pipeline/`，其中包含事件构建、龙头联动、验收器和回归测试。

## 老龙名单

当前固定老龙为九阳股份（002242）和东方海洋（002086）。名单定义于 `lianban-duizhao/pipeline/seal_linkage.py`，修改后运行 `test_seal_linkage.py`，再用 `check_seal_excel.py` 验收目标日期工作簿。

## 规则

封板时间线使用分钟末价格确认上板/炸板，包含盘中触板但收盘未回封股票；工作簿固定含「封板时间线 / 龙头联动 / 地域分类 / 口径说明」四张表。完整字段、数据源、输出和验收规则见本目录 `SKILL.md`。
