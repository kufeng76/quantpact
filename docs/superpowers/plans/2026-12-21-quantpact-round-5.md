# QuantPact 第五轮协同研发计划 · 核对实际参与交易的证券

> 已按单一主线顺序实施，完成统一评审和修复复验。勾选项表示实测完成，外部条件单列。详见[本轮记录](../../STATUS.md#2026-12-21--第五轮协同研发结果)。

**目标**　即使 20 日六项指标全部相同，研究者也能发现抽查日交易证券被替换，停止引用受影响的结果，并在复核恢复后继续复盘。

**架构**　沿用同源交易集合核查、固定算表、双协议重放和受限引用。另按合成规则预先固定五日交易名单，复用现有逐键比较，分别记录数值与名单证据。数契独立验证订单案例，应用可在第四轮 Runtime 上完成全部功能。

**技术栈**　QuantPact 0.1.0a1、DatumPact Runtime 0.2.0a2 本地源码、Python 3.11+、uv、pytest、FastAPI、Jinja2、SQLite、REST、MCP stdio。

**依据**　[产品战略](../../PRODUCT_STRATEGY.md) · [第四轮结果](../../STATUS.md#2026-12-21--第四轮协同研发结果) · [本轮复现](../../STATUS.md#2026-12-21--第五轮协同研发计划与起点复查) · [固定算表](../../live-pilot.md#五日模拟基准的独立推导) · [协作流程](../../datumpact.md#每轮协作流程) · 数契分计划（历史路径 `datumpact/docs/superpowers/plans/2026-12-21-datumpact-round-5.md`）

## 联合排期

一名实施者预计 10 个工作日，D1 从获准开工算起。每步测试通过再交接。外部等待另计。

| 时间 | 顺序与主责 | 交付与交接条件 |
|---|---|---|
| D1 | 数契 DP-TR1 → 应用 QP-25 | 确认试用环境、社区边界和 QP-09 条件，固定两仓起点 |
| D2–D3 | 应用 QP-25 → QP-26 | 离线稳定复现 120 值不变，独立核对五日名单，交付脱敏对照 |
| D4–D5 | 数契 DP-Q9-A → DP-Q9-B | 两版订单工具检出同笔数替换，验证旧规则、授权和恢复，交回判断表 |
| D6–D8 | 应用 QP-27 | 命令行、看板、问答、导出和双批对照统一执行引用限制，覆盖旧记录与重采 |
| D9 | 应用 QP-28 → 数契 DP-Q9 | 同机复测、独立安装、成本和采用判断，汇总实际试用样本 |
| D10 | 应用 → 数契 → 联合评审 | 顺序全量回归，基于开工差异统一评审一次，问题修复复验后回写两仓 |

## 全局约束

- 单用户、已结束的自然日、固定股票池与快照、六项非负整数。先授权再展示，拒绝不带业务值，无数据不补零。模型和浏览器不得指定文件、凭据、SQL、基准或任意回执。
- 仅在私有临时目录演练 MOCK20。保留原有七类输入核验、逐日重算、完整回执、原 v1 算表及摘要。新证据仅覆盖五日当日交易资格。禁止延伸为 MA20 全窗口、所有停复牌事件或真实行情独立验证。
- 先记录两仓实际源码路径、Python、锁文件和工作区文件摘要，保留四轮本地差异。每项先写失败用例，再最小实现、回归并保存本地差异与命令结果。无远端操作。
- 只交换合成场景与脱敏统计。不得依赖数契实验工具，保持旧 Runtime、既有单项协议和授权边界。名单规则由应用持有。

## 重点复核

| 条件 | 验收要求 |
|---|---|
| 交易状态与日线同步错换 | QP-25 证明数值完全相同。QP-26 仍须检出正确日期 |
| 盘中临停、上市首日及复权修订 | QP-26 交易、MA20 资格与数值冲突各自判定 |
| 名单缺日、等长错键、同日重复或基准中途变化 | QP-26 区分证据失效与有效基准下的真实差异，不能降级为数值通过 |
| 旧记录、换批、撤权、切到无效日或待采集样例 | QP-27 不沿用名单结论、排查票据、下载链接或旧会话 |
| 当前已恢复，上次仍冲突 | QP-27 仅恢复当前有效引用。QP-28 回测跨批保护与成本 |

---

## QP-25 · 可重复的同值替换

**文件与接口**　修改 `src/quantpact/providers/synthetic.py`、`src/quantpact/pilot.py`、`src/quantpact/cli.py`、`README.md`、`README.en.md`、`docs/live-pilot.md`。新增 `tests/test_participants.py`。给 `collect`、`refresh` 追加仅限关键字的 `swap_suspension: bool = False`，传入模拟 Market。

- [x] 执行 `uv sync --locked`。记录[第四轮终审基线](../../acceptance.md#第四轮终审后复验)和 [QP-09 条件](../../acceptance.md#第三轮试点条件复核)。在未改动版本按起点实验重放，保留原版与变体的数值核对、查询数和耗时。
- [x] 写 `test_swap_is_rehearsal_only`、`test_swap_preserves_values_but_changes_trading`，运行 `uv run --locked pytest -q tests/test_participants.py` 确认缺少开关。CLI 和两层 Python 入口均要在读凭据、联网或写指针前拒绝缺少演练标志、显式日期、令牌文件或与 `--revised` 同用。
- [x] 新增 `quantpact pilot --rehearse --swap-suspension`。只在合成数据将 02-13 全天停牌从 4 号移至 0 号，联动当日日线、因子和次日参考昨收。上市、池、日历和其他证券保持原状。默认与第四轮修订开关语义不变。
- [x] 独立目录依次采集原版、交换版、原版。断言三个回执独立，20 日共 120 值逐项相同，仅 2025-02-13 的交易集合有一出一入，均为 18 只。复跑上述文件和 `tests/test_pilot.py tests/test_refresh.py tests/test_revision_diagnosis.py`。在双语说明标明会生成新演练回执。

## QP-26 · 五日双重核对

**文件与接口**　新增 `src/quantpact/fixtures/mock20_participants.json`、`src/quantpact/participants.py`。复用 `src/quantpact/universe.py` 和 `src/quantpact/reconcile.py`。修改 `src/quantpact/business_checks.py`、`src/quantpact/cli.py`、`tests/test_participants.py`、`tests/test_reconciliation.py`。拟用 `read_participants(path: Path) -> ParticipantReference` 和 `participant_conflicts(inputs: Inputs, reference: ParticipantReference) -> tuple[str, ...]`。

- [x] 写 `test_reference_is_independent_and_exact`、`test_identity_conflict_without_value_conflict`、`test_reference_change_aborts_check`。运行 `uv run --locked pytest -q tests/test_participants.py tests/test_reconciliation.py`，先证实交换版仍被判为吻合。测试含乱序、重复、缺失、多余、错码、错池、未知日期及同数替换。
- [x] 按下表预先手列 20 个规范代码和各日排除项，注明规则来源、适用池、日期和方法版本。禁止从 Market 运行结果、Inputs、数契输出或收到的日线生成预期。冻结文件摘要仅用于检测改动。加载时先查重复字段与代码、格式、日期全集和子集关系，再建集合。验证安装包可读两份基准。

| 2025 年抽查日 | 排除项及边界 | 应参与证券数 |
|---|---|---|
| 02-13 | 3 号未上市，4 号全天停牌 | 18 |
| 02-14 | 排除 3 号，保留盘中临停的 5 号 | 19 |
| 02-17 | 排除 3 号，保留拆分的 6 号 | 19 |
| 02-19 | 全部，3 号刚上市尚不满足 MA20 | 20 |
| 03-04 | 全部，3 号仍不满足 MA20 | 20 |

- [x] 在既有完整性检查与 REST/MCP 授权核对通过后，按日用 `reconcile(expected, sorted(universe(inputs, day, "MOCK20").trading))` 比较，共 96 个证券日。只把确认的集合差异归为名单冲突，来源不全、未知错误及损坏基准归为核对失败。既有行级重复检查须在集合去重前保留。不得新增产品调用。
- [x] 为 `AuditResult` 和 `AuditStatus` 追加默认空的 `participant_days: tuple[str, ...]`，原数值冲突独立保存。新记录显式标记格式版本并绑定两份基准摘要。沿用刷新锁、唯一运行号与原子写入，核对前后复查回执和双基准，读取时从已核验输入重新计算两类冲突，校验日期、追踪及状态一致性。仅存冲突日期，不存名单明细。失败保留阻断状态。
- [x] 重跑定向测试和三批 CLI。每次 `quantpact reconcile --rehearse` 仍为 30 项、60 个不同追踪，退出码依次 0、1、0，当前指针字节不变。交换版仅报 02-13 名单冲突，第四轮修订版仅报 03-04 数值冲突。另用测试构造两类并存，均不能遗漏。向数契交付用例编号、预期、原判定、新判定、额外调用与下一步。

## QP-27 · 引用限制与恢复

**文件与接口**　修改 `src/quantpact/business_checks.py` 的 `audit_status`、`src/quantpact/diagnosis.py` 的 `diagnose`、`src/quantpact/web.py`、`src/quantpact/templates/daily.html`、`src/quantpact/templates/comparison.html`、`docs/workbench.md`、`tests/test_participants.py`。核查 `src/quantpact/chat.py`、`src/quantpact/report.py`、`src/quantpact/comparison.py` 所有引用入口。

- [x] 写 `test_block_even_when_deltas_are_zero`、`test_legacy_and_damaged_records_cannot_upgrade`、`test_retire_handles_after_swap`、`test_restored_current_keeps_history_blocked`。先确认现有仅检查产品冲突的分支不能覆盖名单异常。接收数契对照表，复用判断原则，保持应用自己的日期与权限规则。
- [x] 有效记录按请求日期取两类冲突的并集。所选日或所引区间命中则停止引用，页面与双批数字对照沿用 409，问答及下载不得返回业务值、差值、个股、差异数量、追踪或隐藏图表。仅对获授权的有效会话提示“交易名单与预期不符，请核查上市和停复牌依据”，不得猜测唯一原因。未覆盖日期明确标为未抽查，保留既有跨日保护。另测单日正常、五日窗口含冲突时只允许引用已分离的安全范围。
- [x] 旧数值记录只能标明原核对范围和“名单未核”，保留旧冲突。旧版通过记录在抽查范围内须重核后才恢复引用，历史批次不能重核时保持该范围的数字对照受限。新记录缺字段、删字段冒充旧版、伪造通过、读取中换批或同快照重采均不能沿用旧结论。受阻记录不能因缺证恢复。无既往记录的新快照沿用[未抽查规则](../../workbench.md#五日业务抽查)。
- [x] 验证恢复前仍阻断，恢复原版并完整重核、重新载入后当前可用，上次冲突仍限制对照。撤权、过期、切换样例、无效日期或待采集页立即停用全部旧票据，失效请求无日期线索。保留第四轮因子诊断。
- [x] 运行 `uv run --locked pytest -q tests/test_participants.py tests/test_revision_diagnosis.py tests/test_reconciliation.py tests/test_comparison.py tests/test_web.py tests/test_assistant.py`。Chrome 320 与 1440 像素各核原版、名单冲突、因子冲突、未抽查、旧版、失效、恢复前、恢复后，共 16 项。另测跨日追问、旧下载及双批排查。

## QP-28 · 成本、取舍和统一验收

**文件**　修改 `tools/benchmark.py`、`tests/test_benchmark.py`、`docs/acceptance.md`、`docs/datumpact.md`、`docs/roadmap.md`、`docs/STATUS.md`。

- [x] 写 `test_participant_query_budget`。用漏判、误报、额外调用及拒绝带值的反例先验证测量能失败。用 `Client.fetch` 分开计数，初始化另记。正常初访 30、再访 6、五日核对 60、完整显式双批对照 252 次产品查询，名单检查新增 0 次。拒绝允许提前终止。
- [x] 相同机器、权限、缓存与输入，第四轮及候选各重放三次。交换检出目标从 0/3 到 3/3，原版与恢复版名单误报 0/6，保留因子定位。报告实际耗时、步骤、改动量、失败分母和应用独立安装结果。将汇总交数契，检查第四轮 Runtime 回退和不依赖数契工具的部署。
- [x] 顺序执行 `uv sync --locked`、`uv run --locked pytest -q`、`uv run --locked python tools/acceptance.py`。本地和干净安装保留原 203 项及新用例，四组双协议通过。100 只、250 日、并发 3、125/125 窗口正确，默认五日 P95 小于 2 秒，较 28.92 ms 明显退化须定位并复测。
- [x] 数契回归后统一评审两仓差异，重点复核基准独立性、旧记录降级、权限、零差值冲突与恢复。每个问题先写失败用例再修复，重跑受影响仓全量。按[交付模板](../../datumpact.md#交付记录模板)分别记录应用采用、数契实验、未验项、回退与重评条件。

## QP-09 · 外部条件

- [ ] 单独确认凭据、授权用途、额度、存储和独立来源，另核历史留存与重放权限。满足条件后按[试点手册](../../live-pilot.md#如何验收)验证 20 日 120 值、240 个双协议追踪及至少五日独立重算。另记录交易资格是否有独立依据。缺项标未验，不向 PILOT20 开放演练开关或套用模拟名单。
