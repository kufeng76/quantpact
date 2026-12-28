# QuantPact 第二轮协同研发计划 · 复盘变化与读取成本

> 延续第一轮，由同一实施者使用 superpowers:executing-plans 顺序执行，最后统一评审。完成验收再勾选，条件未满足时记录原因。

**目标**　研究者能回答“上次核验以后，哪些日期的哪些指标变了”，并能用同一份行情验证数契的性能实验是否改善复盘体验。

**架构**　只比较本机最近两次成功核验的试点批次。每批独立核验、独立取数，展示层按日期对齐。正常看板、问答和单日导出继续固定一批。数契的分段计时与候选优化分别验收。

**技术栈**　Python 3.11+、uv、pytest、FastAPI、Jinja2、SQLite、REST、MCP stdio、DatumPact Runtime 0.2.0a2。

**依据**　[产品战略](../../PRODUCT_STRATEGY.md) · [协作流程](../../datumpact.md) · [首轮结果](../../STATUS.md#2026-12-21--第一轮协同研发结果) · 数契第二轮分计划（同级源码）（历史路径 `datumpact/docs/superpowers/plans/2026-12-21-datumpact-round-2.md`）

[本轮交付、统一评审与复验](../../STATUS.md#2026-12-21--第二轮协同研发结果)。未勾选项由外部条件触发，继续保留。

## 联合排期

按一名工程师合计 10 个工作日估算，D1 为启动日。核心交付为可独立使用的变化对照、可重放的耗时分解及采用决定。真实行情和真人试用等待时间另计。编号只关联本地工作。

| 时间 | 负责人及顺序 | 必须交付的证据 |
|---|---|---|
| D1 | 数契 DP-TR1 复核试用条件，QuantPact QP-13 固定对照环境 | 两仓起点清单、同机基线、真人试用实际状态 |
| D2–D3 | 数契 DP-Q6-A 分段计时 | 门店订单和本机协议测量，区分可归因部分、计时开销与未知耗时 |
| D4–D5 | QuantPact QP-14 保存比较依据、对齐两批 | 原版、同值重采、修订、恢复、失败和滚动窗口测试 |
| D6 | QuantPact QP-15 工作台变化对照 | 一个可复核的操作入口、异常提示、两种屏幕宽度验收 |
| D7–D8 | 数契 DP-Q6-B 决定是否试做一项优化 | 有证据时交付可关闭的候选和回滚结果，否则交付排除项和下一项测量 |
| D9 | QuantPact QP-16 应用复测，数契汇总 DP-TR1 | 同输入配对结果、错误保护对照、外部样本缺口 |
| D10 | 两仓依次回归，一次统一评审 | 两份交付记录、采纳或暂缓理由、剩余风险及重评条件 |

## 全局约束

- 默认使用 MOCK20 与合成订单。PILOT20 真实接入继续执行[试点条件](../../live-pilot.md)。本机单用户、已结束自然日、最近 20 个开市日、六项非负整数保持不变。
- 保持单写锁、原子发布、先授权后读取、失败无数字和页面下载沿用六个追踪编号。状态文件只能提示，旧回执不能授予当前权限。禁止浏览器提交目录、任意快照或 SQL。
- 本轮不新增数契批量端点、跨宿主版本保证、自动切换、交易动作或多用户支持。QP-14、QP-15 可在现有 Runtime 上验收，不依赖 DP-Q6-B 获准。
- 每项先写失败用例、确认失败原因、实现、复跑。只在对应仓库保留可评审差异，真实输入、令牌和本机原始日志不进仓库。

## 重点复核

| 场景 | 期望与任务 |
|---|---|
| A 成功、B 失败、C 成功 | QP-14 比较 A 和 C，失败尝试不占成功序号 |
| 同一输入重新核验，或输入不同但六项相同 | QP-14 区分“重新核验”和“输入变化，六项未变”，不得推断供应商修订原因 |
| 窗口平移或股票池成员变化 | QP-14 分列新增、移出、不可比日期，不将缺日当零或将换池当修订 |
| 页面载入后换批、撤权或单项失败 | QP-15 停止对照，旧链接不跨回执取数，正常已核验批次可独立使用 |
| 计时器、缓存或失败样本制造表面提速 | QP-16 先核对输入、实际命中、请求、追踪和失败率，再比较速度 |

## QP-13 · D1 固定一组可复测的任务

**文件**　沿用 `tools/benchmark.py`、`tests/test_benchmark.py`、`tests/test_batch_evidence.py`，基线写入 `docs/acceptance.md`。首轮数据见[性能分组](../../acceptance.md#第一轮协同复测--dp-q6)。

- [x] 两仓保留运行前文件清单、变更摘要、Python、锁文件及实际安装的 Runtime 来源。QuantPact 尚无首次提交，记录源码摘要。数契同版本候选也要区分源码摘要，不能仅按包版本分组。
- [x] 运行 `uv sync --locked` 和 `uv run --locked pytest -q tests/test_benchmark.py tests/test_batch_evidence.py`，保留原 7 项断言。执行 `uv run --locked python tools/benchmark.py --output var/round2-start.json`，保留首轮文件。
- [x] 固定 100 只、250 日、并发 3、合成快照前缀 `49683ff5f134`，核对 30 个完整窗口各 120 次查询、30 个滚动窗口各 6 次、5 个同日窗口各 6 次、10 个五日跳转各 30 次。记录与首轮无复用中位 2,064.01 ms、P95 2,089.62 ms 及滚动中位 105.10 ms 的差异。先查输入或缓存差异，再交给数契定位。

## QP-14 · D4–D5 最近两次成功核验的对照

**文件及接口**　修改 `src/quantpact/pilot.py`，新增 `src/quantpact/comparison.py`、`tests/test_comparison.py`。复用 `providers/tushare.py` 的 replay、`dpr_client.py` 的 Workspace 和 `report.py` 的 build_report。以 `compare_releases(previous: Pilot, current: Pilot) -> Comparison` 异步返回日期分类和可比日的六项旧值、新值、差值与双方证据。

- [x] 先写 `test_previous_success_only`、`test_legacy_and_broken_reference`、`test_same_capture_new_receipt`。运行 `uv run --locked pytest -q tests/test_comparison.py` 确认缺少比较能力。覆盖首次无前次、A → 失败 → C、同值重采和发布中断。
- [x] 在原写锁中，新回执写入本次六项产品版本、统计口径版本和可选的前次引用，随 `current.json` 一次原子替换。只引用上一份验证成功且同模式的输入摘要、快照摘要、回执标识和必要的版本、时间信息，不嵌套历史链。保留旧格式读取能力，禁止从目录修改时间推断前次。旧回执缺版本依据时标为不可比，积累两份完整回执后再开放对照。
- [x] 前次引用只用于在本机固定目录重放。严格校验摘要、模式、池、成员与版本，重新核对输入、快照和统计区间。当前与前次用各自的隔离工作区按当前有效授权取数，应用不得把回执里的旧计数直接当作查询结果。前次损坏时停止比较，当前复盘不受影响。
- [x] 在 `src/quantpact/dpr_client.py` 复用当前已载入会话的权限检查。历史重放前和交付前都核对当前权限，禁止用新建临时宿主绕过现有拒绝。用 `test_replay_denied_before_read` 核对撤权后未读取历史输入。摘要只用于完整性核对。真实行情未确认历史留存和重放授权时禁用对照。
- [x] 增加 `test_revision_round_trip`。复用 QP-09 模拟因子修订，在 2025-03-04 核对站上 MA20 家数 13 → 12 → 13，差值依次为 −1、+1，其他五项不变。REST 和 MCP 分别复验，保留双方版本、日期、快照和追踪。不能只检查该日，逐一核对窗口内所有变化。
- [x] 增加 `test_shifted_window_and_membership`、`test_different_inputs_same_counts`。先按交易日求交集，再按成员、产品版本及统计口径决定可比性。新增、移出、换池、无重叠、无变化、同值异批分别断言。成员不同的日子不计算差值。复跑新测试及 `tests/test_refresh.py tests/test_provider.py tests/test_batch_evidence.py`。

## QP-15 · D6 在工作台解释变化

**文件**　`src/quantpact/web.py`、`src/quantpact/templates/daily.html`、`src/quantpact/static/workbench.css`、`tests/test_pilot.py`、`docs/workbench.md`。本轮只增加用户主动打开的只读对照，不让助手自动拼接两个批次。

- [x] 先写 `test_comparison_is_explicit_and_pinned`，确认普通页面不运行比较。试点页面提供“与上次核验比较”，只接受当前样例和载入回执标识，服务器自行选择前次。重复点击不能同时启动多次重放。
- [x] 点击后显示两批来源、核验依据、共同日期数、变化日期数、增减和不可比日期。按日展开变化的指标，给出旧值 → 新值和双方追踪。没有上一批时给出原因。只有一批可核验时禁止输出差值。
- [x] 通过 `test_comparison_rejects_stale_or_partial_data` 覆盖开始前和运行中换批、撤权、超时、缺清单、版本错配。结果交付前重新确认回执仍匹配。失败只给诊断，不能返回半份对照。独立页面、问答和下载保持原语义。
- [x] 运行 `uv run --locked pytest -q tests/test_comparison.py tests/test_pilot.py tests/test_web.py tests/test_assistant.py`，再在 320 和 1440 像素验证修订、无变化、拒绝比较及普通导出六条追踪一致。记录首次打开对照的实际耗时和请求数，与普通看板分开。

## QP-16 · D9 验证数契的候选结果

**文件**　`tools/benchmark.py`、`tests/test_benchmark.py`、`docs/acceptance.md`。候选选择与停止条件见数契分计划（历史路径 `datumpact/docs/superpowers/plans/2026-12-21-datumpact-round-2.md`）。

- [x] 使用同一份完成 QP-15 后的应用代码，隔离安装数契基线 A 与候选 B。确认应用进程及其 REST、MCP 子进程实际导入的版本。比较时关闭计时探针、固定窗口顺序、串行运行，按 A/B、B/A、A/B 各跑一对，分别保存输出。无候选时只复验基线，报告未采用原因。
- [x] 建议采用门槛为三对无复用 20 日窗口的 P95 相对改善率中位数至少 20%，至少两对同时改善中位数和 P95。滚动 20 日与默认五日热查询的 P95 相对退化中位数均不超过 10%，默认五日 P95 仍小于 2 秒。改善率按同一对的 (A−B)/A 计算。门槛是本轮评审建议，首轮 2.06 秒仅作历史参照。
- [x] 每轮逐一核对窗口内容、复用日数、协议请求数、执行数、追踪唯一性和失败率。成功样本不得减少。单独重放撤权、混批和失败恢复。任何一次越权读源、错误数字、协议分歧或失败带数据均停止采用。切回 A 再跑定向回归。

## 条件任务与 D10 验收

- [ ] QP-09 真实试点另计。确认授权、凭据、额度、存储和使用范围后，按[手册](../../live-pilot.md)运行 PILOT20，20 日 120 值、240 个追踪，取得独立依据抽查至少 5 日。缺事件样本、外部证据或历史留存权限时单列未验项。沿用首轮未勾选任务，不重复计算完成率。
- [x] 执行 `uv sync --locked`、`uv run --locked pytest -q`、`uv run --locked python tools/acceptance.py`。保留既有 163 项覆盖和四组双协议验收。变化对照、普通看板、历史凭据和数契性能采用分别判定。
- [x] 按[记录模板](../../datumpact.md#交付记录模板)回写 QP-13 至 QP-16、DP-Q3 与 DP-Q6。两仓统一评审后处理问题并复验，记录是否采用、剩余成本和下轮触发条件。未获真实证据继续保留本机试用标识。
