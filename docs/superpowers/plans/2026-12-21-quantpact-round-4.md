# QuantPact 第四轮协同研发计划 · 找出修订影响并验证恢复

> 已完成本地实施、联合评审与修复复验，见[本轮记录](../../STATUS.md#2026-12-21--第四轮协同研发结果)。使用 superpowers:executing-plans 按下表单线顺序实施，两仓完成后做一次统一评审。勾选表示完成验收。外部条件另列。

**目标**　研究者遇到五日核对冲突时，能在不查看受阻数值的情况下确定应检查的输入、涉及的日期、仍未验证的范围，并在修复后验证当前批次是否可用。

**架构**　复用现有模拟行情、最近两次成功回执、逐项授权重放及五日核对。只对已验证的 MOCK20 生成限定字段的诊断提示。行情证据由应用判断，数契独立验证订单排查场景。DP-Q8 为本地提案。

**技术栈**　QuantPact 0.1.0a1、DatumPact Runtime 0.2.0a2 本地源码，Python 3.11+、uv、pytest、FastAPI、Jinja2、SQLite、REST、MCP stdio。

**依据**　[产品战略](../../PRODUCT_STRATEGY.md) · [第三轮结果](../../STATUS.md#2026-12-21--第三轮协同研发结果) · [协作流程](../../datumpact.md#每轮协作流程) · [固定算表](../../live-pilot.md#五日模拟基准的独立推导) · 数契分计划（历史路径 `datumpact/docs/superpowers/plans/2026-12-21-datumpact-round-4.md`）

## 联合排期

一名实施者合计约 10 个工作日。D1 为获准开工日，不含外部授权和招募等待。前一步可独立验证后再移交，统一评审前不安排分段评审。

| 时间 | 主责 | 交付与交接条件 |
|---|---|---|
| D1 | 数契 DP-TR1，随后应用 QP-21 | 确认独立安装、试点条件和受保护范围，固定第三轮起点与复现用例 |
| D2–D3 | 应用 QP-21、QP-22 | 能重复生成原版、修订版和恢复版，核实三种日期集合，提交脱敏问题和对照基线 |
| D4–D5 | 数契 DP-Q8-A、DP-Q8-B | 用门店订单区分失败阶段，复跑恢复与回退，记录可以共用的判断及产品边界 |
| D6–D8 | 应用 QP-23 | 看板提供排查路径，问答和导出沿用引用保护。复核本次恢复和历史冲突并存的情形 |
| D9 | 应用 QP-24，再由数契记录结论 | 对照前后定位能力、查询成本与误判，决定是否复用，汇总实际试用样本 |
| D10 | 应用后数契 | 顺序完成两仓回归，一次独立联合评审，修复复验并回写两仓 |

## 全局约束

- 单用户、已结束的自然日、固定池与快照、原六项非负整数。先授权再读，失败不给业务值。无数据不补零。浏览器和模型不能指定文件、SQL、凭据、基准、任意批次或批准动作。
- 仅在私有临时目录操作模拟数据。保留原始回执和 v1 算表。诊断无权解除冲突、替换基准、修改发布、切回旧批次或自动重试。真实行情需另按 QP-09 核实权限。
- 以每仓开工前文件清单、摘要和本地差异固定起点，保留前三轮未提交工作。各任务先测失败再最小实现，按任务保存可复核差异及命令结果。无远端发布。普通安装兼容第三轮 Runtime，保持 DP-Q7 实验边界。

## 重点复核

| 情形 | 必须成立 |
|---|---|
| 模拟修订参数误用于真实入口 | QP-21 在获取凭据和发请求前拒绝 |
| 三天清单修订、两天指标变化、一天抽查冲突 | QP-22 分类准确，不把未抽查日说成业务出错或业务已核实 |
| 多项输入同时变化或只有修订标签变化 | QP-22 证据不足时保留未知，不由时间相关性推断唯一原因 |
| 切换样例、撤权、换回执、核对文件损坏 | QP-23 不显示旧线索、旧值或追踪，禁止重建宿主绕过失效 |
| 当前已复核通过，上次仍有冲突 | QP-23 当前可独立引用，跨批次数字对照继续阻断。QP-24 复测全程 |

---

## QP-21 · 可重现的修订与恢复

**文件与接口**　修改 `src/quantpact/cli.py`、`src/quantpact/pilot.py`、`README.md`、`README.en.md`、`docs/live-pilot.md`，新增 `tests/test_revision_diagnosis.py`。给现有 `collect`、`refresh` 增加仅限关键字的 `revised: bool = False`，复用 `providers.synthetic.Market.revised`。

- [x] 执行 `uv sync --locked`，记录两仓版本、Python、锁文件、实际加载路径与 [QP-09 条件](../../acceptance.md#第三轮试点条件复核)。只记状态。以第三轮 191 项、默认五日 P95 30.18 ms、首次 30 次和再访 6 次产品调用为回归参照。
- [x] 写 `test_revision_is_rehearsal_only` 和 `test_original_revised_restored`。运行 `uv run --locked pytest -q tests/test_revision_diagnosis.py`，确认缺少修订开关。覆盖显式日期、凭据、缺少演练参数及直接调用两层 Python 入口，非法组合均不能读取凭据、联网或更新指针。
- [x] 提供 `uv run --locked quantpact pilot --rehearse --revised`，沿用原演练私有目录。默认仍生成原版。在同一临时目录用安装好的 `quantpact` 依次执行原版、修订版、原版，每次再执行 `quantpact reconcile --rehearse`。核对前记录各自回执，核对后指针字节不变。三个退出码依次为 0、1、0，每次 60 个不同追踪号。
- [x] 复跑上述测试和 `tests/test_pilot.py tests/test_refresh.py`。为两版 CLI 写明会生成新演练回执，演示使用独立目录。记录当前页面、对照及导出能否给出修订日期和恢复说明。

## QP-22 · 区分输入修订、指标变化和业务冲突

**文件与接口**　新增 `src/quantpact/diagnosis.py`，修改 `src/quantpact/business_checks.py`、`tests/test_revision_diagnosis.py`。给 `AuditStatus` 追加带默认值的 `state`（unchecked、match、conflict、invalid）和 `conflicts: tuple[tuple[str, str], ...]`（日期、产品），保留现有构造兼容。仅在全批核验有效后生成冲突键，按请求范围裁剪。拟用 `diagnose(pair: Comparison, previous: AuditStatus, current: AuditStatus) -> Diagnosis`，仅消费已授权核验的对象，不从提示文案解析状态。

- [x] 先写 `test_revision_sets_are_distinct`、`test_multiple_changes_stay_unresolved`、`test_metadata_only_is_not_a_metric_change`。用 `uv run --locked pytest -q tests/test_revision_diagnosis.py` 确认原版无结构化诊断。锁定以下断言，日期均为 2025 年。

| 项目 | 原版到修订版的验收依据 |
|---|---|
| 输入差异 | 02-28 一条复权因子变化。成员、上市信息、日历、交易状态、日线不变 |
| 清单修订 | 02-28、03-03、03-04 累积修订标识变化，清单状态和应到数不变 |
| 指标变化 | 03-03、03-04 仅站上 MA20 家数变化，02-28 无该指标差异 |
| 业务冲突 | 03-04 在固定五日内且冲突，03-03 未抽查。工作台不展示冲突实际值、预期值及差值 |

- [x] 逐项检查两批 `Inputs` 的七类数据，清单标识与清单内容分开计算。使用 `Comparison.rows` 验证可比日变化，复用 `DailyEngine` 的有效交易日口径核查 MA20 窗口。只有单一因子变化、其余依据一致且窗口覆盖时提示“优先核查复权因子”。更换成员、跨版本、输入不完整、多处改动或无有效对照时不给唯一归因。禁止写死样例日期。
- [x] `Diagnosis` 仅携带白名单类别、输入变更日期、清单修订日期、指标变化日期与名称、抽查冲突位置和下一步。无原始对象、个股身份、业务数字、差值或追踪。无授权或记录失效只保留通用提示。另测同值重采、不同日期修订、停牌跨窗、无历史批次。复跑定向测试和 `tests/test_comparison.py tests/test_reconciliation.py`。将汇总交数契，注明哪些判断依赖行情知识。两仓统一记录用例号、是否可引用、可确认的失败阶段、下一步、额外调用数。只对比可操作性和保护措施，领域失败码各自保留。

## QP-23 · 从受阻页面进入排查并确认恢复

**文件与接口**　修改 `src/quantpact/web.py`、`src/quantpact/templates/daily.html`、`src/quantpact/templates/comparison.html`、`src/quantpact/static/workbench.css`、`docs/workbench.md`、`tests/test_revision_diagnosis.py`。沿用 `compare_current(workspace, current)`、`audit_status` 及 `/compare`。复核 `chat.py` 和 `report.py`，仅在必要时调整提示。

- [x] 写 `test_blocked_page_opens_redacted_diagnosis`、`test_inactive_or_stale_has_no_hint`、`test_recovery_does_not_clear_history`。确认当前失败页缺排查入口。禁止向 HTML、助手回复或下载正文泄出隐藏值、图表数据、完整鉴权信息。
- [x] 仅在已有活跃模拟会话和可对照回执时，给受阻页提供显式排查入口。复用现有 20 日重放和前后授权复核，展示前再次检查会话、两份回执及对账记录。冲突时仍返回 409，仅渲染脱敏诊断，不传原始 `Comparison` 给错误模板。撤权、旧链接、超时、数据偏移、损坏或核对中途换批均不给日期线索或部分结论。
- [x] 提示依次核查输入、重新生成当前演练回执、完整核对、重新载入。恢复版核对前仍阻断，核对后当前看板、助手、单日下载可用，旧票据无效。上批仍冲突时仅提示其历史状态，跨批次差值继续禁止。没有抽查过的新快照仍遵循[第三轮规则](../../workbench.md#五日业务抽查)。
- [x] 运行 `uv run --locked pytest -q tests/test_revision_diagnosis.py tests/test_reconciliation.py tests/test_comparison.py tests/test_web.py tests/test_assistant.py`，全部通过。Chrome 320、1440 像素各验原版、冲突、未抽查、失效、恢复前、恢复后，12/12。检查返回入口、长日期换行及跨日追问。

## QP-24 · 量化效果与联合验收

**文件与接口**　修改 `tools/benchmark.py`、`tests/test_benchmark.py`、`docs/acceptance.md`、`docs/datumpact.md`、`docs/STATUS.md`、`docs/roadmap.md`。对照两版相同模拟输入、权限和缓存状态，汇总结果交给数契。

- [x] 先写 `test_diagnosis_query_budget`，对超额请求、无依据归因或拒绝带值的样本确认验收失败。使用 `Client.fetch` 计数，另记发现与初始化。正常浏览保持 30/6，完整核对仍 60 次，一次完整显式双批重放最多 252 次产品查询，沿用 240 次逐项查询及前后各 6 次授权复核。诊断本身零新增查询。拒绝可提前终止。
- [x] 前后各重放三次，报告四类证据定位正确数、误判、手动查文件次数、首次及重复耗时、文件和代码变化。目标为修订样本 3/3 无需手查即可定位，越权、错报通过、错误归因、泄露均为 0。若数契仅交付内部工具，比较排查步骤与脱敏分类，不宣称已接入通用能力。
- [x] 依次执行 `uv run --locked python tools/benchmark.py --output var/round4-regression.json`、`uv run --locked pytest -q`、`uv run --locked python tools/acceptance.py`。100 只、250 日、并发 3、125 窗全部正确，默认五日 P95 小于 2 秒。明显退化同机重测定位。保留原 191 项、四组双协议及第三轮 Runtime 独立安装，新增测试全部通过。
- [x] 数契独立回归后，按两仓开工快照做一次联合评审。重点核对错误响应、恢复权限和旧版兼容。发现问题先写失败用例，再修复并重跑受影响仓全量。分别按[交付模板](../../datumpact.md#交付记录模板)回写结果、采纳决定、未验项和下一触发条件。

## QP-09 · 外部条件

- [ ] 仅在凭据、用途、额度、存储与独立复核获得确认后，按[试点手册](../../live-pilot.md#如何验收)验证 20 日 120 值、240 个双协议追踪和至少五日独立重算。历史留存、重放另核权限。未满足时保留未验，模拟修订诊断不开放到 PILOT20。
