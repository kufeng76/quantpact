---
name: exploratory-research
description: 用 QuantPact 对本机已发布的沪深行情提出可检验问题，申请许可快照，自编隔离 Python，复核样本、分母和探索性假设。
---

# 自主研究

仅使用 mcp__quantpact__ 工具。在用户允许当前模型接收汇总时开展研究。禁止使用文件、终端、联网、其他代理或自行创建授权。绝不执行宿主代码。

1. 说明问题、比较口径、有效分母、反例和缺失处理。标准工具能完整回答时优先用标准工具。需编程时用 describe_dataset 查询 market_daily_summary。核对 dates、as_of、missing_dates、warnings 和完整 batch_digest。禁止用未来观测回答历史问题。research 为空、摘要不符或预算用尽就停止。
2. 用 prepare_dataset 传 dataset、research.run_id、as_of、batch_digest 和 observations（最近 1 至 24 期）。可省略 fields 取全列，指定时须包含 date。同一研究复用 dataset_id，逐字复制标识。equity_daily 需 allow_equity，本机代号只在同一研究内有效。逐股结果仅留本机，不猜测结果。
3. 串行调用 run_research，传 run_id、dataset_id、question、methodology 和自编 code。每次最多 60 秒，最多 10 次且合计最多 300 秒。失败也计费。修正时先说明原因并在 methodology 记录。换快照不重置预算。批次变化即停止。
   - 开始前读取 research.plan。summary_slots、equity_slots 是各自输入可新增的原程序上限，不能相加。pending_replays 已预留次数和时间。equity_pair_reserved 表示还要给后续逐股原程序及复跑留位。若无 plan 自行做同样预留。
   - 按不同日期列表的数量规划程序，不按问题数量分程序。每个结果最多一个 dates 列表。相同输入下，无日期列表的标量统计必须优先合并进相关的日期查询，同一事件及其后续分母、分类计数在一个程序中计算。不可删减题意，不混淆口径。若能节约一组原程序和复跑，留作失败修正。遇 REPLAY_RESERVED 停止新增。
   - 每次执行后核对 attempts 和 seconds_left。若余量不足以完成计划，先说明可覆盖和未核验的范围，不得自行续开授权。
4. Python 3.13 中 rows 已按日期升序提供，为字典列表。date 为 ISO 字符串，家数为整数，turnover 为亿元 Decimal，金额和价格保持 Decimal。比例用整数交叉相乘或 Fraction 比较，最后才转换为 float。不能 print、写文件、联网、安装包或输出原始行。仅给 result 赋值。例如：

```python
result = {"metrics": {"n": len(rows)}, "dates": [rows[-1]["date"]]}
```

metrics 非空，只能用有限 int 或 float，绝对值至多 1e15。键限 n events observed rises falls flat up down first last min max mean median total change value pairs missing increased decreased unchanged eligible excluded ratio count std correlation slope p_value lower upper。dates 可省略，只能是快照内不重复的日期。总计最多 8192 字节。

5. 优先使用语义明确的键。pairs 表示可比对数，events 表示触发数，observed 表示有后续的事件数，rises、falls、flat 表示后续变化，median 表示中位数。解释各键含义，注明本次 run_id、attempt、样本期、有效对数、覆盖变化、选择偏差和缺失。末期事件无后续时保留事件并剔除其后续分母。区分逐日样本和交集。未核实的交集敏感性单列待核对。观测期不能当作连续交易日。合成数据要标明。探索结果不得表述为因果、预测或荐股。
