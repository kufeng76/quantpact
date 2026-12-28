# QuantPact 第六轮协同研发计划 · 确定历史冲突对均线引用的影响

> 已按单一主线顺序实施。两仓完成后统一评审一次，修复并复验通过。见[交付记录](../../STATUS.md#2026-12-21--第六轮协同研发结果)。未勾选项仍待外部条件。

**目标**　研究者在冲突日离开看板后，仍能识别哪些 MA20 结果使用了有争议的交易历史，并继续查看有依据的当日行情。

**架构**　保留现有 v2 核对记录、数值基准、交易名单及双协议读取。服务端从已核验输入和名单重建争议历史，按实际引用日期与指标决定可用范围，展示前剔除受限结果。数契独立验证订单双版本说明，不承担证券交易日规则。

**技术栈**　QuantPact 0.1.0a1、DatumPact Runtime 0.2.0a2 本地源码，Python 3.11+、uv、pytest、FastAPI、Jinja2、SQLite、REST、MCP stdio。

**依据**　[产品战略](../../PRODUCT_STRATEGY.md) · [第五轮结果](../../STATUS.md#2026-12-21--第五轮协同研发结果) · [本轮复现](../../STATUS.md#2026-12-21--第六轮协同研发计划与起点复查) · [既有引用规则](../../workbench.md#交易名单与引用范围) · [协作流程](../../datumpact.md#每轮协作流程) · 数契分计划（历史路径 `datumpact/docs/superpowers/plans/2026-12-21-datumpact-round-6.md`）

## 联合排期

一名实施者预计 10 个工作日，D1 自获准起算，外部等待另计。每步定向验证通过后再交接。

| 时间 | 顺序与主责 | 交付与交接条件 |
|---|---|---|
| D1 | 数契 DP-TR1 → 应用 QP-29 | 复核试用、社区任务与 QP-09 条件，冻结两仓起点，逐日复现 |
| D2–D3 | 应用 QP-29 → QP-30 | 确定历史影响日期、受限产品与可单独引用范围，交付脱敏判断表 |
| D4–D5 | 数契 DP-Q10-A → DP-Q10-B | 用既有订单试跑验证仅单版可用、两版可解释和拒绝，交回规则和成本 |
| D6–D8 | 应用 QP-31 | 对齐看板、图表、质量详情、问答和导出，验证历史冲突与恢复 |
| D9 | 应用 QP-32 → 数契 DP-Q10 | 测量误用、误阻断、调用量、耗时与回退成本，作采用判断 |
| D10 | 应用 → 数契 → 统一评审 | 顺序独立全量验证，两仓一次联合评审，修复复验并更新记录 |

## 全局约束

- 仅在私有临时目录使用 MOCK20。保留单用户、已结束自然日、固定池和快照、原六项非负整数、原始回执和校验。先核授权、版本和完整性，拒绝不交付数字，缺失不补零。
- 新限制只处理已确认的五日交易名单冲突。保留第五轮数值冲突、直接名单冲突、未抽查、旧版、同快照重采与撤权规则。不可根据汇总值相同、可见区间缩短或重开会话解除限制。
- 已知历史依赖意味着证据不足，不能断言后续均线一定错误。未检出影响也不能宣称完整历史独立验证。未获授权不接入真实行情、模型或外部数据。浏览器和模型不得选择证据文件或自行缩小依赖。
- 每仓记录分支、实际源码、Python、锁文件和开工清单摘要，保留前五轮本地差异。按任务先写失败用例，再最小实现和回归，保存本地差异与日志。无远端操作，不引入数契实验依赖。

## 重点复核

| 条件 | 验收要求 |
|---|---|
| 争议日从五日看板移出，仍进入均线 | QP-29、QP-30 依赖不随显示窗口消失，不能只查当前日期 |
| 争议证券被错误排除、盘中临停、后续又停牌 | QP-29 比较双向差集，验证第 19、20 根有效日线边界，不按自然日推算 |
| 只有均线受限，仍能查当日行情 | QP-30、QP-31 仅保留独立可用项，不把局部复盘标为全部核验通过 |
| 页面隐藏了数字，历史 JSON、图表、追问或下载仍可读到 | QP-31 在进入所有输出前剔除受限项，检查原始响应及票据 |
| 重核、同值重采、失效或当前恢复 | QP-31、QP-32 重新判定范围，拒绝旧引用，恢复当前不清除上批冲突 |

---

## QP-29 · 确认均线依赖的争议交易日

**文件与接口**　新增 `src/quantpact/trend_scope.py`、`tests/test_trend_scope.py`。复用 `src/quantpact/participants.py`、`src/quantpact/universe.py` 和 `src/quantpact/indicators.py` 的交易及有效日线口径。拟用 `trend_dependencies(inputs: Inputs, reference: ParticipantReference, days: tuple[str, ...]) -> tuple[tuple[str, str], ...]`，输出按目标日、争议日排序的去重日期对。

- [x] 执行 `uv sync --locked`，记录[试点条件](../../acceptance.md#真实行情接入前的检查表)。按[名单互换演练](../../live-pilot.md#演练交易名单互换)采集原版、互换版并分别核对。保存 02-12、02-13 和后续 13 日各入口的起点行为、调用数及耗时。日期均在 2025 年。
- [x] 写 `test_conflict_outlives_visible_window`、`test_missing_and_extra_bars_are_symmetric`、`test_twentieth_valid_bar_expires_dependency`。运行 `uv run --locked pytest -q tests/test_trend_scope.py`，确认当前缺少依赖判断。互换版应恰有 13 对。断言 `assert pairs == tuple((d, "2025-02-13") for d in sorted(pilot.counts) if d > "2025-02-13")`，首日 02-14，末日 03-04。原版与仅因子修订版应为空。
- [x] 逐抽查日对比预设与实际交易集合，临时保留对称差。对当日参与的争议证券，检查从目标日倒查有效日线是否要经过该争议日。争议日之后至目标日含当天已有 20 根有效日线才脱离该项影响。少于 20 根且需经过争议日时，哪怕实际跳过了该日也须限制。当前不参与的证券不单独触发。只处理早于目标日的冲突，直接冲突交给 QP-30。
- [x] 对照 DailyEngine 验证上市边界、盘中临停计入、全天停牌跳过、周末、后续停牌延长影响、两次冲突重叠及缓存顺序无关。使用加长的纯合成输入测第 19/20 根，禁止改动固定算表。历史日历、交易状态或依据不全时返回核验失败，不得当作无影响。复跑上述测试及 `tests/test_participants.py tests/test_revision_diagnosis.py`。

## QP-30 · 同一份证据给出一致的引用范围

**文件与接口**　修改 `src/quantpact/business_checks.py`、`src/quantpact/diagnosis.py`、`tests/test_trend_scope.py`、`tests/test_reconciliation.py`。在 `AuditStatus` 末尾添加默认空的 `trend_dependencies: tuple[tuple[str, str], ...]`。保持 `audit_status(pilot, day, *, days=None, historical=False)` 签名。新增 `restricted_products(status: AuditStatus, day: str) -> frozenset[str]`。原 blocked 继续表示整个请求不可引用。

- [x] 写 `test_scope_uses_receipt_not_visible_days`、`test_direct_or_invalid_precedes_partial_view`、`test_only_trend_products_are_limited`。先验证现有状态在 02-20 未表达历史影响。逐项断言下表，另测换回执、缺基准、撤权、旧版和两类冲突并存。
- [x] 完成原有回执、基准和追踪核验后，用完整五日依据推导历史影响，再裁剪到请求日期。仅在有历史依赖且无直接阻断时标记 `state="limited"`。受限产品精确为 `trend.ma20_eligible_count` 和 `trend.above_ma20_count`，同时屏蔽其比例、差值和派生描述。断言 `assert restricted_products(status, "2025-02-20") == {"trend.ma20_eligible_count", "trend.above_ma20_count"}`。保持运行时原始状态、数值和 v2 记录不变。不得持久化证券差集。

| 场景 | 预期结果 |
|---|---|
| 02-12 及更早无已知依赖日 | 保留现有未抽查说明，正常读取 |
| 02-13 或展示区间含 02-13 | 原直接冲突整段阻断。02-14、17、18、19 的五日看板仍返回 409 |
| 02-14 至 03-04 单日，或从 02-20 起的五日看板 | 标明 02-13 历史名单待复核，仅限制所涉日期的均线。保留当日交易、涨、跌、平及上涨占比 |
| 仅因子修订或两类冲突并存 | 03-04 直接数值冲突仍阻断，不能因局部可用而绕过。禁止把所有数值冲突按名单传播 |
| 授权、输入或核对依据失效 | 整体失败，不能退到四项行情。旧版、从未抽查和重采仍按第五轮分别处理 |

- [x] 当日涨跌按当日行情提供的 `pre_close` 计算。明确未独立验证供应方的历史昨收推导，禁用昨日争议记录自行补算。若后续改变计算依赖，须重新判定可保留范围。
- [x] 运行 `uv run --locked pytest -q tests/test_trend_scope.py tests/test_reconciliation.py tests/test_participants.py`。将用例编号、可用与受限类别、拒绝优先级、下一步和额外调用数交数契，不交换个股或订单身份。

## QP-31 · 工作台、助手与报告采用同一限制

**文件与接口**　修改 `src/quantpact/report.py`、`src/quantpact/web.py`、`src/quantpact/assistant.py`、`src/quantpact/chat.py`、`src/quantpact/templates/daily.html`、`src/quantpact/templates/comparison.html`，核查 `src/quantpact/static/charts.js`、`src/quantpact/static/assistant.js`，更新 `docs/workbench.md`、`docs/live-pilot.md`。新增 `src/quantpact/citation_view.py` 和 `tests/test_trend_citations.py`。在新模块定义 `project_report(report: Report, status: AuditStatus) -> ReportView`，避免 report 与核验模块循环导入。仅投影已获准输出的事实，保留六个展示位置，受限值为 None。勿改变原 Report 的质量语义或缓存。

- [x] 接收 DP-Q10 的对照表，对齐“独立可用、仅部分可用、必须拒绝”的含义。保留应用自己的授权和交易日规则，禁止导入订单工具。
- [x] 写 `test_market_only_page_and_export`、`test_cross_day_follow_up_and_quality`、`test_hidden_fields_never_reach_client`、`test_recovery_keeps_old_scope`。在原版、互换、恢复三批上复现旧页面、导出和问题仍会给出均线结论。保留第五轮 02-14 单日导出 200 和 overview 为 answer 的断言，增加内容限制。
- [x] 服务端在序列化前逐日生成展示对象。无直接阻断时五日看板可用，显示“仅展示当日行情，均线所需历史名单待复核”、来源日期和重核步骤。图表断开受限区段。质量详情、HTML、隐藏标签、JSON、历史行、比例、追踪及下载均不得携带受限值或受限追踪，不出现“6/6 通过”或“均线样本为零”。禁用仅靠 CSS 隐藏。
- [x] 单日导出只写可引用的四项及范围说明，禁止使用旧票据绕过。助手 up 等当日指标照常回答。单日 overview 仅返回四项行情事实和明确提示，重新构造文字。quality 明示限制。02-14 单日概览断言 `assert len(answer["facts"]) == 4`，验证产品键恰为四项 market 指标，且正文及依据不含受限事实。ma20、eligible 或需要受限指标的跨日比较返回 stop，无 facts 或差值。混合范围的多日概览不拼接半份答案。继续对每次追问及确认核权，先验证完整原响应再裁剪。
- [x] 直接冲突、旧版、无效日期、换池、权限失效、恢复前及旧下载维持现有拒绝。仅在完整重核并重新载入后恢复当前批次。旧批次仍冲突时禁止双批数值对照。排查须区分直接冲突日和受影响的均线日期，不能宣称均线数值一定改变。
- [x] 执行 `uv run --locked pytest -q tests/test_trend_scope.py tests/test_trend_citations.py tests/test_participants.py tests/test_reconciliation.py tests/test_revision_diagnosis.py tests/test_comparison.py tests/test_web.py tests/test_assistant.py`。Chrome 320、1440 像素各验原版、直接冲突、区间含冲突、仅历史影响、未抽查无影响、因子冲突、旧版、失效、恢复前、恢复后，共 20 项。另查图表、质量详情、跨日追问与下载原文。

## QP-32 · 量化效果与统一验收

**文件**　修改 `tools/benchmark.py`、`tests/test_benchmark.py`、`docs/acceptance.md`、`docs/datumpact.md`、`docs/roadmap.md`、`docs/STATUS.md`。新增 `async def measure_trend_scope() -> None`，内部测量命令拟为 `uv run --locked python tools/benchmark.py --trend-scope`。

- [x] 先写 `test_trend_scope_budget`，对漏挡受限值、误挡当日行情、虚假全通过、重复取数及拒绝带值确认测量失败。用 Client.fetch 单独计协议查询、初始化和发现。保持普通初访 30、再访 6、五日核对 60、完整显式双批对照 252，范围判定新增产品查询 0。
- [x] 相同机器、输入、授权及缓存各重放三组。每组 13/13 单日导出与均线问答不再引用受限值，13/13 上涨问答可用，9/9 已移出冲突日的五日看板正确限制均线，4/4 含冲突日的看板维持阻断。原版、恢复版及边界样本误阻断 0。单列普通看板、受限看板与显式重放耗时。将收益与改动量交数契。
- [x] 执行 `uv sync --locked`、`uv run --locked pytest -q`、`uv run --locked python tools/acceptance.py`、`uv run --locked python tools/benchmark.py --output var/round6.json`。本地和干净安装保留 219 项并通过新增用例，四组双协议通过。第五轮 Runtime 独立复验。100 只、250 日、并发 3、125/125 窗正确，默认五日 P95 小于 2 秒。以第五轮终审同机复测 33.00 ms 为参照，明显退化时重复测量并记录系统负载和请求分段。
- [x] 数契单仓回归后按开工差异统一评审一次，重点检查日期边界、错误降级、序列化泄露和旧票据。问题先复现后修复，重跑受影响仓全量。按[交付模板](../../datumpact.md#交付记录模板)回写结果、未验范围、回退与重评条件。判断无法可靠完成时暂停关联引用，不恢复无提示的旧输出。

## QP-09 · 外部条件

- [ ] 另核凭据、授权用途、配额、存储、历史留存、重放和独立交易资料。满足条件后按[试点手册](../../live-pilot.md#如何验收)验证 20 日 120 值、240 个双协议追踪和至少五日独立重算。记录是否有足够的历史日线和事件依据。条件缺失标未验，模拟规则不扩展到 PILOT20。
