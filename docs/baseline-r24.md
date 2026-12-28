# QuantPact × DatumPact 独立服务架构基线

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

2026-12-24 · R21–R24 已验收合入 · [联合验收](phase-acceptance-r21-r24.md) · [运维手册](services-operations.md) · [制品与接口清单](contracts/r24-services.json)

**已交付的是可选历史对照链路。** QuantPact 的日常工作台默认读本机研究数据。DatumPact 独立运行时为授权消费端提供只读数据产品。启用或退出对照均不改变正式市场概览、问答、自选、文稿或采集调度。合入源码与部署运行中的服务分别管理。

## 运行边界

```text
上游行情 → QP 显式采集与核验 ──→ 本机核验依据 ─────────────┐
                     │                                  │
                     └→ 交付清单 + SQLite → DP 管理端    │
QP 指标定义 → 六个 DPS 产品包 → 试跑、审批、激活 ──┘      │
                                         ↓              ↓
                                  DP 已发布集合      QP 独立复算
                                         ↓              ↓
                                  DP 回环 REST ←→ QP 后端 → 数据中心
```

| 责任 | QuantPact（QP） | DatumPact（DP） |
|---|---|---|
| 定义与数据 | 固定名单、上市及交易依据、因子、指标口径、独立预期、产品包 | 核验包、绑定、历史快照、清单和质量条件，保存批次与回执 |
| 在线服务 | 发起受限查询，整轮核验、展示差异，保留本地独立工作能力 | 每次核对身份、范围、产品与发布，执行只读查询，生成追踪号 |
| 权限与发布 | 上游凭据仅供采集器使用，消费凭据留在后端 | 管理员本机配置来源、审批和回退，HTTP 只开放消费能力 |
| 变更 | 维护应用、指标及业务反例，独立升级工作台 | 维护通用引擎、管理工具、授权与协议，独立升级宿主 |

默认 QP 安装不依赖 dpr、mcp 或同级源码。DP 安装不依赖 quantpact。协议实验室和一次性验收脚本可以编排临时进程，日常工作台不管理 DP 生命周期。两端采用单机独立目录、环境、进程和回环端口。同一系统账号下，目录隔离不能防止该账号改写文件。跨机和多租户部署另行设计。

## 版本与兼容

验收代码为 QuantPact `60486ec`（0.1.0b2.dev24）及 DatumPact `ed0d82d`（0.2.0a2，引擎同 `c0f4709`）。同名 Runtime 曾有不同内容。复现时核对源码提交与 wheel 摘要，逐项核对 DPS 制品。软件版本、产品版本、数据修订与发布代次分别记录。清单中的摘要用于核验完整性，来源可信度仍取决于交付渠道。

| QP 模式 | DP 要求 | 已验收范围 |
|---|---|---|
| 默认 `quotes` | 无 | 本机独立研究 |
| `--compare-port` | 原 v1 宿主 | WATCH01 上涨家数 25 日，不能证明跨请求同批 |
| `--batch-port` | v2 合成专用宿主 | WATCH01 六项 6 日，首日获取 pin |
| `--fixed-port` 及本机依据、回执 | v2 真实历史专用宿主 | PILOT20 六项 20 日，从首日请求起携带已核验的 pin |

三种对照模式互斥。v2 专用绑定对 v1 与 MCP 隐藏。旧协议继续使用独立旧工作区。不得将不同宿主或不同代次的结果拼接为一组。

## 三份交付契约

### 1. 数据批次

QP 先在私有目录生成和校验，再以目录改名交付 `batch.json` 和 `snapshot.sqlite`。DP 只接收可信来源的完整单文件 SQLite。行情凭据、本机 reference、稿件与模型设置不随批次交付。

- 固定 `format=1`、`domain=watch-pool`、`calculation=breadth-ma20-v1`。来源和范围配对、具体日期、字段集合见[清单](contracts/r24-services.json)。`sha256` 覆盖快照，`input_digest` 标识归一化输入。
- `days` 按日递增，`day`、`members`、`expected` 与审批计划逐项一致，`revision` 记录源修订。应到数来自独立业务依据。文件摘要不能证明数据齐全。
- `batch` 为来源批次编号。初始 `parent` 为 null，修订使用新编号并传当前活动 pin。同号同内容只返回原发布回执。同号异内容、过期父标识或任一项不通过均不切换。
- 发布回执包含 `batch / generation / manifest / sha256 / contracts / previous / action / pin`。manifest 为清单摘要，contracts 为每个产品的版本、制品和绑定摘要。pin 为移除 pin 字段后按键排序、紧凑 ASCII JSON 的 SHA-256。previous 指向上次激活，回退时原始清单中的 parent 保持不变。回退生成新 pin。

### 2. 指标产品

六个产品版本均为 1.0.0，按单日、单池执行。DPS 目录包含 runtime.yaml、product.odps.yaml、两份 contracts 下的输入输出契约以及 query.sql。制品摘要按这五个文件的相对路径和内容规范化计算。每项输出仅一列非负整数，列名为标识中点号后的部分。

| 产品 | 核验口径 |
|---|---|
| market.traded_count | 当日有资格且参与交易的成员 |
| market.up_count | 收盘高于参考昨收 |
| market.down_count | 收盘低于参考昨收 |
| market.flat_count | 收盘等于参考昨收 |
| trend.ma20_eligible_count | 具备 20 个有效复权收盘价 |
| trend.above_ma20_count | 当日复权收盘价严格高于含当日在内的 20 日均值 |

上涨、下跌、平盘之和等于参与交易且等于应到数。站上家数不超过合格家数，合格家数不超过参与交易。产品变更须提供独立预期和反例，另建候选宿主完成整组审批。范围、绑定和计划变更同样需复审。只有受控边界内的数据修订走批次流程。

### 3. 查询与拒绝

QP 后端通过 Bearer 请求头访问本机服务。v1 用 `GET /v1/products/{name}` 描述和 `POST /v1/products/{name}/query` 查询，请求仅含 day 和 pool_id。v2 使用 `POST /v2/batches/query`，每次查询一个已结束的交易日，由宿主决定完整产品集合。以下为合成模式首笔请求。

```json
{"domain":"watch-pool","scope":"WATCH01","day":"2026-12-16"}
```

后续加上同一 `pin`。真实历史模式首笔也必须加上回执 pin。成功响应逐项核对 HTTP 200、OK、产品、版本、结果列、计数、唯一 trace_id，并核对 release、observation、domain、scope、source、calculation、parent 和 input_digest。窗口齐全后才展示。局部数值不同可标为差异，协议失败、撤权、混批或整组关系错误清空本轮。v2 失败不含 data，不能补零。新一轮重新授权，页面展示完成时间，不承诺推送已完成后的权限变化。

## 后续协作

各自发布、测试、回退。新增跨产品需求时，由提出方附最小复现、业务依据、协议影响与回退方法，双方评审后再决定是否联合实施。破坏性变更保留旧入口或使用新标识并行验证。阶段结项不排入 R25。后续事项见 [QP 路线图](roadmap.md) 与数契仓库的 `docs/03-roadmap.md`。
