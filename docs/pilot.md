# QP-09 · Tushare Pro 行情适配与模拟试点

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

[项目首页](../README.md) · [日频口径](daily.md) · [验收记录](STATUS.md) · [真实试点条件](acceptance.md#真实行情接入前的检查表)

[沪深 20 股试点手册](live-pilot.md)提供授权采集命令、双协议逐日核验和工作台演练步骤。

**本页记录原模拟阶段。** 真实日线入口及当前限制见[真实日线查看](live-pilot.md#真实日线查看)。 已用 HTTP 模拟响应验证采集和修订。真实接口的权限、频率、分页细节和数据口径仍待授权后验证。本轮没有接入真实行情，没有更改数契运行时、工作台默认样例或模型配置。

## 复现一次修订

在 QuantPact 目录运行。需要同级数契源码。模拟命令不读取 Tushare 凭据，网络传输由进程内的 `httpx.MockTransport` 替代。

```sh
uv sync --locked
uv run --locked quantpact tushare-demo
uv run --locked pytest tests/test_provider.py -q
```

命令模拟 2025-01-06 至 2025-03-04 的 42 个开市日和 20 只虚构证券。日历只按周一至周五生成，包含模拟停牌、盘中临停、拆股和新上市。第一个版本使用原始因子，第二个版本修订 2025-02-28 的一条因子。每版 290 个成功响应，页长 7，两版共 580 页。限流和其他故障由单独的用例注入。

| 末日 2025-03-04 | 交易 | 上涨 | 下跌 | 平盘 | MA20 合格 | 站上 MA20 |
|---|---:|---:|---:|---:|---:|---:|
| 原批次 | 20 | 14 | 3 | 3 | 19 | 13 |
| 因子修订后 | 20 | 14 | 3 | 3 | 19 | 12 |
| 重放原批次 | 20 | 14 | 3 | 3 | 19 | 13 |

命令输出两组 `root`、`revision` 和 `snapshot`。前者是可独立导入的七表 CSV 目录，后两者分别是末日输入修订摘要和发布的 SQLite 摘要。用任一版本返回的目录替换下方的 `<root>`。本地 CSV 仍可独立使用。

```sh
uv run --locked quantpact ingest '<root>'
uv run --locked quantpact daily --root '<root>' --pool-id WATCH01 --day 2025-03-04
```

默认写入 `var/tushare-demo/captures/<输入摘要>/` 和 `var/tushare-demo/releases/`，可用 `--out` 更改根目录。工作台不会自动加载新批次。测试中的数契宿主只装载本轮生成的合成数据。

## 数据契约和校验

[Pro 客户端](../src/quantpact/providers/pro.py)使用固定 HTTPS 端点、POST 和显式字段列表，禁用环境代理及跳转。响应按字段名映射，十进制数直接解析为 Decimal。参数、行宽、主键、范围、日期和数值校验不通过时中止本次采集。请求使用的令牌、服务端原始错误消息和请求体不会写入缓存或诊断。[Tushare HTTP 说明](https://tushare.pro/document/1?doc_id=130)

| 来源 | 转换及保护 |
|---|---|
| 调用方的股票池 | `Pool(name, members)` 保存每条 `Member(ts_code, start, end)`，使用左闭右开区间。证券代码必须保留六位数字和 SH 或 SZ 后缀，例如模拟代码 `699000.SH` 转为 `SH699000`。成员资格独立提供，重叠区间拒绝 |
| [stock_basic](https://tushare.pro/document/2?doc_id=25) | 按代码查上市、退市或暂停上市记录，核对交易所、板块、币种和日期边界。当前将退市日作为排除边界，真实接入前核对供应商定义 |
| [trade_cal](https://tushare.pro/document/2?doc_id=26) | 按股票池涉及的交易所分别查询，逐自然日检查覆盖。七表只有一份日历，沪深日历不一致时阻断 |
| [suspend_d](https://tushare.pro/document/2?doc_id=214) | 用停复牌事件生成交易状态。S 且无时段按整日停牌处理，明确的单段日内停牌仍需日线。R 且无时段按复牌处理。冲突、多个不一致事件、无法识别的时段均拒绝 |
| [daily](https://tushare.pro/document/2?doc_id=27) | 读取原始收盘价与供应商提供的参考昨收。核对日线集合和上述应交易集合。缺行不能反推成停牌。首次入池前可保留上市以来的区间内历史供均线使用 |
| [adj_factor](https://tushare.pro/document/2?doc_id=28) | 每根有效日线必须有正因子。模拟统一采用收盘价乘因子的口径。缺因子中止采集，禁止用 1 代替 |
| 派生发布清单 | 按成员历史、上市边界、开市日和停复牌记录得到应到数，核对日线与因子后生成。真实试点仍需独立核查上游事件是否取全 |

**分页和去重。** 默认每页 500 行，每个接口参数组合最多 100 页。读取响应顶层或数据层的 `has_more`，下一页按实际收到的行数推进 offset。缺标志且满页时继续探测。相同主键和内容的重叠行只计一次，重复整页无进展、同键异值、分页标志冲突或超过上限均失败。模拟页长不代表真实接口的限制。稀疏事件接口即使返回空页也无法单独证明供应商数据完整。

**限流与重试。** 单个客户端串行请求，默认相邻请求启动间隔至少 1.25 秒。网络超时、临时连接故障、HTTP 408、429、指定的 5xx 和明确频率超限的业务响应，默认最多重试两次，退避 1 秒、2 秒。遵循 Retry-After，分钟限流至少等待 60 秒。单次所需等待超过 60 秒就中止。40203 同时可能表示权限不足，遇到权限错误、日级或小时级配额及不明错误直接失败。实际间隔须按获授权的账户和接口设置，不提供跨进程配额协调。

**缓存和修订。** 每次 `fetch` 都重新采集，成功后原子写入完整的标准化批次。重复导入相同内容复用原目录。`source.json` 保存首个成功批次的 UTC 起止时间、模拟标识和页数等，时间代表采集时间，不能证明市场当时可知信息。输入修订按时间累积，因此相同区间内的历史更正会改变当天及后续修订摘要。该摘要由应用生成。刷新失败不会自动读取旧值。显式调用 `replay(cache, digest)` 时重算七表摘要。保留受限目录，摘要可检出内容差异，无法替代独立的来源认证。

## Python 调用

以下代码完全离线。开始与结束日期都包含在查询区间内，调用方要把均线预热历史算入开始日期。

```python
from pathlib import Path
import httpx
from quantpact.providers.pro import ProClient
from quantpact.providers.synthetic import Market
from quantpact.providers.tushare import TusharePro, replay

market = Market()
cache = Path("var/tushare-demo/captures")
with ProClient("synthetic", transport=httpx.MockTransport(market), interval=0, page_size=7) as client:
    data = TusharePro(client, cache).fetch(market.pool, market.days[0], market.days[-1])
assert replay(cache, data.digest) == data
```

运行 `quantpact pilot` 时，CLI 读取本机凭据并显式启用 `live=True`。工作台启动和离线演练不会请求真实行情。实际使用前先确认授权和数据使用范围，凭据从本机受限配置传入，真实缓存放在仓库外，禁止交给内置演示的自动模拟审核流程。

## 尚未验证的真实场景

1. 核对账户权限、接口分页及限额、允许的存储与使用范围，验证空结果、截断、修订和跨接口更新时差。无法确认覆盖度时仅做诊断。
2. 用独立依据核实沪深交易日、上市退市、首次入池前历史、退出后再入池、停复牌及公司行动。如果缺少再入池期间的连续历史，保留均线未就绪状态。
3. 按[试点门槛](v0.1.md)选 20 至 100 只已授权证券，验证至少 20 个连续实际开市日，另备预热历史。逐日核对集合，抽 5 日独立重算六个指标，覆盖停牌、除权、样本不足和真实修订回放。
4. 宿主权限和审批另行验收。保留单用户模拟试用标记，未验证项不得依据模拟结果转为已通过。
