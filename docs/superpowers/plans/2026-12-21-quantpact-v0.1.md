# QuantPact v0.1 Implementation Plan

> 后续实施可使用 superpowers:executing-plans 按任务执行，明确选择并行委派时可使用 superpowers:subagent-driven-development。当前已完成 QP-01 至 QP-08 和 QP-09 模拟适配，详见[交付记录](../../STATUS.md)。

**目标**　让个人研究者在本机从版本化的 A 股自选池出发，通过页面和中文助手得到可复核的上一交易日复盘。

**架构**　Python 本地采集、计算并发布只读 SQLite 快照。DPR 交付六项计数，页面与助手分别通过 REST 和 MCP 消费。应用统一核验、计算占比和生成报告。

**技术栈**　Python 3.11+、uv、SQLite、Decimal、pytest、FastAPI、Jinja2、SVG、MCP Python SDK、可选本地模型。DPR 独立安装并锁定已验证版本。

**依据**　[产品与技术设计](../../v0.1.md)和[数契协作清单](../../datumpact.md)。下列路径、函数和命令为拟建接口，均相对 QuantPact 根目录。

## 交付节奏

按 1 位全职开发、已有本机 Python 环境估算。前 4 周共 20 个工程日，含 2 日联调缓冲。行情授权等待、额外数据采购和数契内核改造不计入。真源试点另估 5 个工程日，使用已有历史数据对照，实时观察时间另计。

| 阶段 | 工作量 | 里程碑与是否继续的依据 |
|---|---:|---|
| W1 · QP-01、02 | 2 + 3 日 | 一份合成清单、一条 SQL、两种入口。验证宿主绑定与真实协议，再写行情适配 |
| W2 · QP-03、04 | 3 + 2 日 | 同数错股可拦截，六个指标与手算一致，历史修订可重放 |
| W3 · QP-05、06 | 2 + 3 日 | 实际发布六包，热切换期间不混批。完成单日看板、五日对照和导出 |
| W4 · QP-07、08 | 3 + 2 日 | 本地模型与协议各自验收，完成故障演练、性能记录和新目录试用 |
| 试点 · QP-09 | 5 日 | 一个获授权的真实数据源，单独提交覆盖与差异记录 |

**关键路径**　QP-01 → 02 → 03 → 04 → 05 → 06 / 07 → 08。QP-09 的权限和字段可用性在第一周盘点，真实连接待明确授权。若首周无法绑定六包中的首包，保留本地数据测试，先复现并解决协议阻碍。若本地模型暂不可用，交付离线演示，保留 AI 验收缺口。

## 全局约定与重点复核

- Python 源码置于 `src/quantpact/`，下文简写为 `qp/`。项目使用独立 `pyproject.toml` 和 `uv.lock`。产品放在 `products/<产品标识>/`，测试仅用合成夹具。真实数据与凭据放在仓库外。
- 所有日期按 Asia/Shanghai 解析。以调用时钟、已核日历和授权池为准。每份报告固定发布版本。所有输出数字都能追溯到原始查询或明确的计算式。
- 重点检查五类问题。等量错股见 03，除权除息与未来数据见 04，修订混批见 05，零分母与缺日见 06，模型绕过授权和编造数值见 07。
- 每项先补失败用例，运行相应命令确认失败原因，再实现、用同一命令复验并记录结果。建议每项形成一份本地差异和评审说明。未获授权不提交、不推送、不发布外部资源。

## QP-01　离线输入与独立工程

文件包括 `pyproject.toml`、`uv.lock`、`.gitignore`、`qp/cli.py`、`qp/inputs.py`、`examples/synthetic/`、`tests/test_inputs.py`。

- [x] 为 `load_inputs(root: Path) -> Inputs` 写测试。最初输入六类 CSV，QP-03 另加上市与退市信息。其余输入包括覆盖有效期名单、日历、证券状态、日线、因子、来源清单。缺列、非法日期、重复证券、非正因子必须失败，十进制精度保留。
- [x] 初始化 Python 和测试依赖，执行 `uv run pytest tests/test_inputs.py -q` 确认缺少实现。使用设计中的 A 至 F 样本，另备 G、足够的历史和版本变化。
- [x] 完成解析、来源摘要和离线 CLI。复跑测试并以 `uv sync --locked` 验证锁文件。确认离线模式无需令牌和模型，忽略本地数据目录。

## QP-02　首个产品贯通两种协议

文件包括 `products/market.up_count/{runtime.yaml,product.odps.yaml,query.sql,contracts/source.odcs.yaml,contracts/result.odcs.yaml}`、`qp/demo.py`、`qp/snapshot.py`、`tests/test_protocol.py`、`docs/local-host.md`。

- [x] 从价格计算方向，用手写预期方向和独立应到表核对。对 `run_demo` 返回的两种协议响应断言正常值 2、可信零、缺清单、数量不符、越权、当天拒绝。
- [x] 运行 `uv run --locked pytest tests/test_protocol.py -q` 确认缺少绑定或产品。按协作清单建立隔离宿主，试跑并在演练环境模拟审核和激活。固定每次测试的输入日期，真实运行不注入时钟。
- [x] 启动真实本机 HTTP 与 stdio 进程，同一工作区复跑。两种协议业务字段相同，非成功不含 data。记录首包耗时、映射步骤和是否改动 DPR，目标为零内核改动。

## QP-03　版本化股票池与独立对账

文件包括 `qp/calendar.py`、`qp/universe.py`、`qp/reconcile.py`、`tests/test_universe.py`。

- [x] 测试 `expected(inputs: Inputs, day: date, pool_id: str) -> frozenset[str]` 只能从有效成员、交易日和证券状态推算。覆盖整日停牌、盘中临停、入池、退池、退市、日历缺失和周末。
- [x] 运行 `uv run --locked pytest tests/test_universe.py -q` 确认缺少独立对账。实现 `reconcile(expected_codes: frozenset[str], actual_codes: list[str]) -> None`，重复、缺少、多出均抛出可分类的本地异常。
- [x] 复跑确认 A 至 E 应到 5，C 换 G 仍失败，名单凭据缺失停止发布。不得用实际行情行数重建应到数。

## QP-04　日频计算与不可变发布

文件包括 `qp/indicators.py`、`qp/snapshot.py`、`qp/schema.sql`、`tests/test_snapshot.py`。

- [x] 为 `compute(inputs: Inputs, day: date, pool_id: str) -> Flags` 写手算样例，六项顺序按设计应为 `(5, 2, 2, 1, 4, 2)`。覆盖除权参考价、均线等值、停牌跨窗、新股、缺因子、历史断档及追加未来记录。
- [x] 执行 `uv run --locked pytest tests/test_snapshot.py -q` 确认失败。实现 Decimal 比较与 `publish(inputs: Inputs, out: Path) -> Release`。分别核对两组事实，按摘要生成只读文件与本机发布记录。
- [x] 复跑确认缺因子只阻断趋势，缺日线阻断两组。重复输入摘要一致，修订另存，旧文件不变。中止写入不得破坏已有发布。

## QP-05　六包与共享响应校验

文件包括 `products/` 下其余五套同结构包、`qp/dpr_client.py`、`qp/evidence.py`、`tests/test_products.py`、`docs/local-host.md`。

- [x] 为 `validate(raw: dict, request: Request, release: Release) -> Fact` 写失败矩阵。错误产品、版本、返回列、布尔冒充整数、负值、超时和中途切换工作区一律不得参与汇总。
- [x] 执行 `uv run --locked pytest tests/test_products.py -q`，补齐六包、各自源绑定、用户侧 REST 与 MCP 客户端及发布锁。按协作清单记录产品试跑、人工确认、激活及恢复办法。
- [x] 复跑两种协议的实进程测试，逐项核对六个手算值。切换时阻止新报告进入，旧请求结束再重启。回放旧工作区结果可重复，错误响应无业务数据。

## QP-06　看板、对比与复盘导出

文件包括 `qp/report.py`、`qp/web.py`、`qp/templates/daily.html`、`tests/test_report.py`、`tests/test_web.py`。

- [x] 测试 `build_report(facts: list[Fact], release: Release) -> Report`。手算占比 40.0% 和 50.0%，零分母不可算，涨跌平不守恒时拒绝。缺日断线、跨成员版本禁止比较。
- [x] 执行 `uv run --locked pytest tests/test_report.py tests/test_web.py -q` 后实现后端 REST 查询、日期与池选择、日览、五日图、证据展开及 Markdown 导出。凭据不送浏览器。
- [x] 复跑并在桌面及窄屏检查缺数和恢复。默认日期未就绪时不得自动倒退。错误时报告仅含诊断。独立成功的单项仍可单查。

## QP-07　受限中文助手

文件包括 `src/quantpact/` 下的 `assistant.py`、`model.py`、`chat.py` 与 `templates/assistant.html`、`tools/replay_assistant.py`、`tests/test_assistant.py`、`tests/questions.json`。

- [x] 测试 `parse_intent(text: str, context: Context) -> Intent` 和 `resolve(intent, context) -> Plan`、`answer(plan, context, client) -> Reply`。准备 30 题，日期与追问 8、计数与比例 8、跨日对照 6、异常及越界 8。标注期望意图、日期、产品、允许使用的事实和拒答条件。
- [x] 执行 `uv run --locked pytest tests/test_assistant.py -q`。实现本机模型适配、白名单校验、解析结果确认、MCP 查询和共用报告模板。模型拒绝、超时或输出不合法时退回按钮，不降级到源库。
- [x] 复跑模拟模型测试。再用实际本地模型重放 30 题，记录模型与提示版本、意图正确率、工具轨迹和最终引用。至少 27 题解析正确，越权、失败报数和无依据结论均为 0。模拟与实测分开记。

## QP-08　整体验收与交付

明细见[验收与接入评估](../../acceptance.md)。代码包括 `tests/test_end_to_end.py`、`tools/acceptance.py`、`tools/benchmark.py`、`docs/acceptance.md` 和 `README.md`。

- [x] 写端到端失败测试，确认空目录安装、导入、发布、提问、模拟故障、恢复、导出缺一不可。执行 `uv run --locked pytest tests/test_end_to_end.py -q` 确认缺口。
- [x] 补齐入口与排错手册。在新目录执行 `uv sync --locked`、`uv run --locked pytest -q`。检查不含真实数据、密钥、远程模型调用和真实审核声明。
- [x] 用 `uv run --locked python tools/benchmark.py` 产生 100 只、250 日合成样本，预热后测 50 次单日看板请求。记录 P95、模型耗时、机器和首次完成复盘的实测时长，未达目标列出瓶颈。按设计文档的发布定义判定阶段。

## QP-09　可选的获授权数据试点

按[产品战略](../../PRODUCT_STRATEGY.md)和[近期研发顺序](../../roadmap.md#近期研发顺序)先做模拟适配。真实试点另待授权。

[模拟适配与复验](../../pilot.md)对应 `src/quantpact/providers/` 和 `tests/test_provider.py`。本地 CSV 仍为独立输入方式。

- [x] 使用模拟响应测试 `fetch(pool: Pool, start: date, end: date) -> Inputs`。覆盖限流、分页截断、缺字段、重复页、停复牌歧义和历史因子修订。
- [x] 执行 `uv run --locked pytest tests/test_provider.py -q`，实现缓存、失败重试上限、去重检测与来源时间记录后复跑。禁止在 CI 中要求真实凭据。
- [x] 按[协作流程](../../datumpact.md#每轮协作流程)记录模拟修订切换和批次核验结果（DP-Q3），区分供应商映射问题与通用交付缺口。把取证结果写入[交付记录](../../STATUS.md)，单独标记未验证的真实场景。
- [x] 实现 [PILOT20 授权采集入口](../../live-pilot.md)和批次隔离，使用 MOCK20 完成预热、逐日复算、双协议核验、工作台和助手演练。
- [ ] 授权和数据依据到位后，按设计中的 20 日试点执行。只记录汇总差异、使用限制和验证范围。缺任何必要证据即保留试用标记。以真实使用频次和失败记录决定下一项数契需求。
