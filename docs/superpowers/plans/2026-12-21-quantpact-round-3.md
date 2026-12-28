# QuantPact 第三轮协同研发计划 · 五日独立对账演练

> 已完成本地研发、统一评审和修复复验，见[本轮记录](../../STATUS.md#2026-12-21--第三轮协同研发结果)。沿用 superpowers:executing-plans，由同一实施者顺序执行，完成后两仓统一评审。勾选表示实测通过，未触发的外部条件单列。

**目标**　研究者在引用复盘数字前，能分清哪些日期只做了同源复算，哪些指标与事先准备的业务预期一致，哪些仍需调查。先交付可离线运行的 MOCK20 演练。

**架构**　保留现有 20 日采集、独立算法复算及双协议核验。单独读取预先确定的五日样本，按日期、范围、产品和版本逐项对照，结果绑定到完整回执。业务核对与运行时状态分开呈现。应用独立完成，通用部分在数契做对照实验。

**技术栈**　Python 3.11+、uv、pytest、FastAPI、Jinja2、SQLite、REST、MCP stdio。起点为 QuantPact 0.1.0a1 与 DatumPact Runtime 0.2.0a2 的第二轮本地源码。

**依据**　[产品战略](../../PRODUCT_STRATEGY.md) · [第二轮结果](../../STATUS.md#2026-12-21--第二轮协同研发结果) · [试点验收](../../live-pilot.md#如何验收) · [协作编号](../../datumpact.md#建议交给数契评审的需求) · 数契第三轮计划（历史路径 `datumpact/docs/superpowers/plans/2026-12-21-datumpact-round-3.md`）

## 联合排期

按一人合计 10 个工作日估算，D1 为获准开工日。外部等待另计。第二轮无复用 20 日 P95 配对改善率中位数已达 77.27%，本轮保留性能回归，优先验证业务口径。

| 时间 | 主责与任务 | 本段结束的判据 |
|---|---|---|
| D1 | 数契 DP-TR1 复核新手条件，随后应用 QP-17 | 固定两仓源码、基准样本、试点缺口和本轮失败用例 |
| D2–D3 | 应用 QP-18 本机五日对账 | 30 项与预期逐项核对，60 个双协议结果可追踪，反例不能通过 |
| D4 | 数契 DP-Q7-A 复现订单口径分歧 | 证明单样本局限，量出重复工作，决定是否试做通用核对器 |
| D5–D6 | 数契 DP-Q7-B 交付多样本实验 | 有通用证据才抽取共用判断，否则保留订单实验与应用独立路径 |
| D7–D8 | 应用 QP-19 工作台、问答与导出 | 研究者能查看覆盖、发现冲突、定位原因，过期或撤权不沿用旧结论 |
| D9 | 应用 QP-20 回测，数契汇总试用 | 同批对照两种实现，决定采用或留在应用。记录实际试用人数 |
| D10 | 两仓顺序回归、统一评审 | 一次跨仓评审、修复复验、分别回写交付记录和路线图 |

## 全局约束

- 默认只用合成输入。真实采集、独立证据使用、历史留存与重放分别确认。无凭据或授权时不联网，模拟通过不能解锁 PILOT20。无真人样本不报告通过率。
- 保持单用户、已结束自然日、固定股票池及快照、六项非负整数、先授权后读取。非 OK 无数据，缺数不补零。浏览器和模型不能提交路径、SQL、期望值、凭据或任意批次。
- 对账只读，不能发布产品、覆盖成功回执、替用户批准或切回旧批次。原始文件及真实业务明细只留私有目录。只在两仓共享合成复现及汇总。
- 每项先写失败测试，记录失败原因后最小实现并复跑。分仓保存可审查的变更。DP-Q1 至 Q6 沿用原重评条件，DP-Q7 为本地提案，不预设新协议、公开接口或发布。

## 重点复核

| 情形 | 必须成立 |
|---|---|
| 用本次返回值回填，或同源数据冒充外部依据 | QP-17 记录来源、制作方法与未核实范围。程序无法凭摘要证明来源独立 |
| 两协议一致但业务口径错 | QP-18 单列业务冲突，不改变数契原始状态，不给出通过结论 |
| 少一天、重复一天、错池或版本不匹配 | QP-18 无法完成核对，不能通过重复项凑满 30 项 |
| 同值重采、换批、切换样例或会话失效 | QP-19 旧结论失效，不能靠新建宿主绕过拒绝 |
| 仅抽查五日，其他日期或事件未覆盖 | QP-19、QP-20 其他日期仍显示未抽查，不从五日外推整批可信 |

## QP-17 · D1 固定试点条件与样本

**文件**　修改 `docs/live-pilot.md`、`docs/acceptance.md`。拟新增 `src/quantpact/fixtures/mock20_checks.json` 及 `tests/test_reconciliation.py`。

- [x] 两仓记录分支、工作区差异、源码摘要、Python、锁文件、实际安装包来源。运行 `uv sync --locked`、`uv run --locked pytest -q tests/test_benchmark.py tests/test_comparison.py`。保留第二轮 175 项应用测试、205 项数契测试及[性能参照](../../acceptance.md#评审后最终测量)。
- [x] 对照[接入检查表](../../acceptance.md#真实行情接入前的检查表)，分别列出凭据可用性、接口额度、数据用途、存储、重放、独立对照来源、审核人及缺失项。只记状态。凭据存在不能代替授权。
- [x] 先固定 MOCK20 原始版的 2025-02-13、02-14、02-17、02-19、03-04，覆盖全天停牌、盘中临停、模拟拆分、上市后样本不足和修订对照。由合成规则和独立算表推导六项整数，保留逐日计算说明。不得由 pilot.check、产品查询、页面或回执生成答案。3 月 4 日原版应为 [20,14,3,3,19,13]。基准必须先于待测运行固定。
- [x] 建立两类文件。固定预期含样本标识、模拟来源、口径、日期、池、产品版本、六项预期及事件标签。单次运行清单另记预期文件摘要、目标回执和运行时间。区分“预期文件没变”和“本次运行仍有效”。先用原版、修订版复现同源复算均通过但业务预期不同的场景。

## QP-18 · D2–D3 离线核对与异常阻断

**文件及接口**　新增 `src/quantpact/business_checks.py`，修改 `src/quantpact/cli.py` 和 `pyproject.toml`（合成基准纳入安装与构建缓存），保留 `src/quantpact/reconcile.py` 现有成员集合核对职责，复用 `pilot.load_pilot`、`Client.checked_day`、`comparison.ensure_current`。拟提供 `read_reference(path: Path) -> Reference` 和异步 `reconcile(workspace, pilot, reference) -> AuditResult`。

- [x] 写 `test_reference_is_exact`、`test_equal_protocols_wrong_expectation`、`test_non_ok_has_no_result`、`test_receipt_changes_during_run`。执行 `uv run --locked pytest -q tests/test_reconciliation.py`，确认缺少核对功能。拒绝重复键、布尔值、负数、越界日期、未识别的版本、错池、缺项或多项。
- [x] 拟新增 `uv run --locked quantpact reconcile --rehearse`，仅接受固定演练来源，未指定演练模式时拒绝真实读取。先检查回执和授权，再以同一会话逐日查询。五日 × 六项 × 两协议，校验 60 个不同追踪号、同一快照和完整结果。发现或额外权限检查另计。只读核验不得修改 current.json。缺少基准或回执时只给准备步骤。验证顺序为 `uv run --locked quantpact pilot --rehearse`、`uv run --locked quantpact reconcile --rehearse`、`uv run --locked quantpact web --rehearse`。源码目录和全新安装都要能找到同一份合成基准。
- [x] 原版预期 30/30 一致。用修订版核对原预期，3 月 4 日站上 MA20 实际 12、预期 13，报告冲突，逐项核对其余样本。复原后重新核对。另测同值异批、确认零值、清单缺失、撤权、超时和掉线。权限或运行失败不给出部分业务结果，业务冲突只提示日期、指标和需要核查的依据。
- [x] 在私有目录以原子替换保存完成或失败状态，绑定模式、完整回执、输入、快照、产品及口径版本、基准摘要与运行标识。单次失败不能留下可误认的新通过标识。复跑上述测试及 `tests/test_refresh.py tests/test_batch_evidence.py`，记录独立实现的文件数、代码量、调用数和耗时。

## QP-19 · D7–D8 在复盘中呈现证据范围

**文件**　`src/quantpact/web.py`、`src/quantpact/templates/daily.html`、`src/quantpact/static/workbench.css`、`src/quantpact/report.py`、`src/quantpact/chat.py`、`tests/test_pilot.py`、`tests/test_assistant.py`、`docs/workbench.md`。共用 `audit_status(pilot, day) -> AuditStatus`，只在已授权路径使用。

- [x] 先写 `test_unchecked_day_stays_unchecked`、`test_conflict_blocks_citation`、`test_stale_or_revoked_evidence`。运行页面与助手定向测试，确认现有页面缺少对账范围与冲突保护。
- [x] 明示同源复算 20 日、模拟预期抽查 5 日、所选日是否参与、冲突项和未验证事件。缺少预期时保留原有单批试用并标“未抽查”。核对文件损坏、中断或换批后若无法确定最近结论，明确标为失效，禁止继续引用旧结论。已知冲突须经同一目标的完整复核通过才可解除。出现冲突时阻止受影响日期的数值引用、包含该日的完整趋势、助手结论和正常导出，给出诊断和重核步骤。不修改底层 OK 状态。
- [x] 对照、页面、问答、导出复用同一判定。变更回执、切换样例、撤权、损坏或过期时停止引用旧核对结论。保留第二轮 active_only、单批导出六个追踪及失败无数据保护。禁止普通浏览自动执行 60 次重查。
- [x] 运行 `uv run --locked pytest -q tests/test_reconciliation.py tests/test_pilot.py tests/test_comparison.py tests/test_web.py tests/test_assistant.py`，再以 320 和 1440 像素检查通过、未抽查、冲突、失效及恢复。新增公开命令同步更新两个 README。

## QP-20 · D9–D10 回测与统一评审

- [x] 在 `tools/benchmark.py`、`tests/test_benchmark.py`、`docs/acceptance.md` 先写 `test_case_review_parity` 和 `test_no_implicit_audit_requests`，确认不一致和额外调用会使验收失败，再记录同一批合成输入的应用独立实现与数契候选结果。只使用已核验的合成观察，不跨仓读取真实输入。按产品、版本、日期、池和样本标识组成唯一键，先验证两协议一致，再生成每项一条观察。候选只在隔离实验中使用，普通安装在原版 Runtime 上仍能运行。若无候选，保留应用路径并记录原因。
- [x] 正常、零值、错误预期、缺项、重复、错版本、错范围、非 OK、换批、撤权全部判定正确。任一错报通过、错误引用或拒绝带数字即否决候选。对照两种实现的接入工时、应用专用判断代码量、调用量和运行耗时。只有可复用、消除重复判断且不增加业务查询时才建议采用。
- [x] 运行 `uv run --locked pytest -q tests/test_benchmark.py tests/test_reconciliation.py` 和 `uv run --locked python tools/benchmark.py --output var/round3-regression.json`。按第二轮配置测 100 只、250 日、并发 3。原 125 个窗口逐一核对，默认五日 P95 仍小于 2 秒，普通浏览不增加产品调用。报告显式核对的额外耗时。若出现明显退化，先同机重测并定位，不用跨日单次测量推断收益。
- [x] 依次执行 `uv run --locked pytest -q`、`uv run --locked python tools/acceptance.py`，保留四组双协议验证。数契独立回归后做一次统一评审，修复并复验。按[模板](../../datumpact.md#交付记录模板)回写两仓，分别判定演练、数契实验、应用采用与真实验收。
- [ ] 外部条件任务沿用 QP-09。获明确授权后，另按手册完成真实 20 日 120 值、240 个追踪和至少五日原始行情与事件独立重算。由独立来源核实日历、成员、停牌、复权及修订。缺项继续标未验，第三轮的模拟命令不开放真实对照。
