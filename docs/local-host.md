# 在独立本机宿主复验上涨家数

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

[快速体验](../README.md) · [实际验证记录](STATUS.md)

在 QuantPact 根目录运行 `uv sync --locked` 和 `uv run --locked quantpact demo`。需要同级 `../datumpact` 源码。uv 用相对路径构建运行时依赖，使用 QuantPact 自己的虚拟环境。锁定了依赖版本，路径依赖的源码内容仍取决于同级工作树，复测基线为 DatumPact `899bd1d`。

## 七份输入文件

[合成样例](../examples/synthetic)是一个单池的批次。日期为 ISO 格式，证券代号 A 至 G 均虚构。数据中的日历只供演示。

| 文件 | 内容与核验 |
|---|---|
| listings.csv | 上市日含当天，退市日起不再交易，空退市日表示未指定终点 |
| members.csv | 池、证券和左闭右开的有效期。12 月 10 日起 E 替换 G |
| calendar.csv | OPEN 或 CLOSED，指定需要核验的日期 |
| sessions.csv | 每日证券交易状态。F 为 SUSPENDED，整日停牌，不应提供日线 |
| bars.csv | 原始收盘价 close 和当日参考昨收 pre_close。十进制严格比较，不先舍入 |
| factors.csv | 正复权因子，在上涨家数演示中只做格式检查并纳入摘要，在 daily 的趋势指标中参与计算。涨跌方向直接用参考昨收 |
| manifest.csv | 独立的日期、池、状态、应到总数和修订标识。严禁由实到日线反推应到总数 |

`ingest` 执行 CSV 级别检查，字段、键或数值错误会报告文件与行号。随后 `demo` 做表间核验。新增池外证券、停牌日线、缺交易状态、独立名单与应到总数冲突会阻断建库。仅缺日线时保留短批次供 DPR 对账，便于演示其他日期仍可查询。合成数据中的 A 只比参考价高极小的十进制差值，用来捕捉二进制浮点舍入误差。

## 宿主与产品绑定

1. [snapshot.py](../src/quantpact/snapshot.py) 写入临时 SQLite 的 market_flags、market_batch。明细中每个证券只有方向标记，不向查询端传递原价。
2. demo.py（历史路径 `src/quantpact/demo.py`） 建立仅本次运行使用的 host.json。market_readonly 绑定这两张表，pool_reader 只获 WATCH01 权限。当前 DPR 使用 effectiveStations 槽位，在专用身份里映射股票池。不要复用其他系统的账号或站点授权。
3. 通过数契 CLI 导入产品包（历史路径 `products/market.up_count`），选最早的完整历史批次试跑。通过后只在临时演示宿主模拟 approve 和 activate。没有可试跑批次时停止。真实审核和长期部署未验证。
4. 同一宿主分别启动 `serve --port 0` 和 `mcp`，HTTP 仅监听 127.0.0.1 随机端口，MCP 通过标准输入输出通信。随机令牌只用于本次运行，配置仅存其摘要。调用结束后清理进程和文件。
5. REST 请求 `POST /v1/products/market.up_count/query`，请求体示例 `{"day":"2026-12-16","pool_id":"WATCH01"}`。MCP 依次使用 `search_products`、`describe_product` 和 `query_product`，查询参数示例 `{"product_id":"market.up_count","parameters":{"day":"2026-12-16","pool_id":"WATCH01"}}`。同时检查 HTTP 状态码与业务状态匹配。两端业务字段相同，耗时和 trace_id 各自独立。

## 七个场景

| 日期 | 股票池 | 场景 | HTTP | 两种协议业务结果 |
|---|---|---|---:|---|
| 2026-12-16 | WATCH01 | 5 条日线，A、B 涨，C、D 跌，E 平 | 200 | OK，up_count 为 2 |
| 2026-12-15 | WATCH01 | 5 条完整，均未上涨 | 200 | OK，up_count 为 0 |
| 2026-12-14 | WATCH01 | 有行情、无发布清单 | 409 | NOT_READY |
| 2026-12-11 | WATCH01 | 缺 C，应到 5 实到 4 | 422 | CHECK_FAILED，规则 reconcile |
| 2026-12-10 | WATCH01 | 清单标记 LOADING | 409 | NOT_READY |
| 2026-12-16 | WATCH02 | 没有该股票池授权 | 403 | FORBIDDEN |
| 上海时区当天 | WATCH01 | 自然日尚未结束 | 400 | INVALID_ARGUMENT |

单独复验缺数可运行 `uv run --locked quantpact demo --day 2026-12-11 --json`。两份响应都应省略 data。独立价格变动测试用临时副本把 C 改为上涨，预期两端同步从 2 变为 3。测试命令为 `uv run --locked pytest tests/test_protocol.py -q`。
