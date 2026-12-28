# QuantPact 第七轮协同研发计划 · 重新核对后如何继续复盘

> 已按单一主线顺序实施并统一评审一次，修复和全量复验见[本轮记录](../../STATUS.md#2026-12-22--第七轮协同研发结果)。未勾选项仍待外部条件。

**目标**　研究者在旧页面继续提问、确认或下载时，能识别核对依据已变化。重新打开页面后，只按本次核对的可用范围继续复盘。

**架构**　复用现有回执、核对记录、工作区会话及下载票据。服务端将页面和对话绑定到一次核对，输出前复查。导出注明生成时的依据。数契独立验证同次试跑的单文件交付，不引入跨仓运行依赖。

**技术栈**　QuantPact 0.1.0a1、同级 DatumPact Runtime 0.2.0a2 本地源码，Python 3.11+、uv、FastAPI、Jinja2、REST、MCP stdio、pytest、Chrome。

**依据**　[产品战略](../../PRODUCT_STRATEGY.md#每轮如何决定做什么) · [协作流程](../../datumpact.md#每轮协作流程) · [第六轮结果](../../STATUS.md#2026-12-21--第六轮协同研发结果) · [起点复查](../../STATUS.md#2026-12-22--第七轮协同研发计划与起点复查) · [引用规则](../../workbench.md#历史名单影响哪些指标) · 数契分计划（历史路径 `datumpact/docs/superpowers/plans/2026-12-22-datumpact-round-7.md`）

## 联合排期

一名实施者预计 10 个工作日。D1 自获准起算，外部等待另计。每步定向测试通过才交接。

| 时间 | 顺序与主责 | 可验收交付 |
|---|---|---|
| D1 | 数契 DP-TR1 → 应用 QP-33 | 复核新手、社区、真实试点条件和两仓基线，重现旧操作跨次继续 |
| D2–D3 | 应用 QP-33 → QP-34 | 固定核对身份，验证旧追问、旧确认及查询途中的切换，交付脱敏场景 |
| D4–D5 | 数契 DP-Q11-A → DP-Q11-B | 同次生成完整订单说明，模拟写出中断，交回判断和成本 |
| D6–D8 | 应用 QP-35 | 串起看板、助手、报告与重新载入，完成浏览器验证 |
| D9 | 应用 QP-36 → 数契 DP-Q11 | 同机复测，按误续、误拒、查询、耗时和维护量决定采用范围 |
| D10 | 应用 → 数契 → 统一评审 | 顺序独立全量验收，一次联合评审，修复后复验并回写 |

## 全局约束

- 单用户、已结束自然日、固定 MOCK20、既有六项非负整数和 v2 记录。保留旧版、未抽查、同值重采、直接冲突、仅均线受限、失效、撤权与历史对照规则。普通样例和 PILOT20 行为不变。
- 核对身份只用于拒绝过期引用。不得代替授权、发布、快照校验、逐项质量检查或本次引用范围判断。先核验原响应，再裁剪事实。拒绝不交付数字、追踪或旧原因。缺失不补零。
- 只在本机临时目录操作合成数据。模型和浏览器不得指定核对文件、运行号或缩小范围。不上传报告，不新增远端服务、外部凭据、模型依赖或后台轮询。
- 固定开工分支、源码路径、锁文件和文件清单摘要，保留前六轮差异。每项先跑失败用例再最小实现，留存定向结果和本地差异。未经授权不提交、推送、发布或联系他人。

## 重点复核

| 输入或故障 | 应有行为 |
|---|---|
| 首次核对前的页面，随后发现名单争议 | QP-33、34 旧提问、确认、追问、缺项原因和下载均失效 |
| 回执、数字和结论相同，核对运行已变 | QP-33、34 禁止只比较快照、显示文案或日期 |
| 模型解析中或最后一条 MCP 查询期间重核 | QP-34 不签发可继续使用的确认，不交付半份答案 |
| 同次核对下跨日、两标签页、局部受限 | QP-34、35 不误拒合法行情，保留直接冲突优先及有效会话 |
| 旧页面重置对话、浏览器返回、旧文件再次打开 | QP-35 不自动重发，不让用户误认旧内容为当前结论 |

---

## QP-33 · 区分采集批次和核对次数

**文件**　修改 `src/quantpact/business_checks.py`，新增 `tests/test_audit_binding.py`。复用 `pilot.py`、`comparison.ensure_current` 和 `business_checks.audit_status`。不改磁盘格式。

- [x] 运行 `uv sync --locked`。记录[试点条件](../../acceptance.md#真实行情接入前的检查表)。以开工副本运行下述场景，记录每步状态、返回事实数与 `Client.fetch` 次数，不保存实际数值。
- [x] 临时目录 `await pilot.refresh(home, rehearse=True, swap_suspension=True)`，只载入一次工作台，固定 2025-02-20。每次先取页面下载链接、`overview` 的 turn、模拟 `Intent(intent="up")` 的 confirm，再 `await run_check(home)`。共三次，覆盖首次核对和两次同结论重核。分别请求旧 previous、confirm、why 和下载。起点应为追问 3/3 返回四条、确认 3/3 返回两条、下载 3/3 拒绝。
- [x] 写 `test_unchecked_to_limited_changes_binding`、`test_equal_outcome_new_run`、`test_same_run_different_days`、`test_invalid_never_matches_unchecked`。在已获准的 MOCK20 上断言 `assert before != first and first != second`，同次 02-12 和 02-20 的身份相同。运行 `uv run --locked pytest -q tests/test_audit_binding.py`，先见新接口缺失。
- [x] 定义冻结的 `AuditBinding(receipt: str, run: str | None)` 及 `audit_binding(pilot: Pilot, status: AuditStatus) -> AuditBinding`。只接受当前回执和完整核验的运行标识。仅真正从未抽查且无同快照标记才用 None。旧版按原有合法运行号绑定，不提升资格。已完成核对但所选日未抽查时仍有运行号，不能仅凭 `state="unchecked"` 推断从未核对。区分记录不存在、运行中、失败、损坏、缺标记、缺依据和重采。无效依据抛 `Invalid`，包括非字符串运行号。保持日期状态与核对身份分离。
- [x] 增加 `current_binding(pilot: Pilot) -> AuditBinding` 用于早期失效检查，仅核实当前回执、核对文件是否有效及所属运行，复用既有证据校验逻辑。对外不返回核对结论或日期。测试 `assert current_binding(pilot) == audit_binding(pilot, status)`。该检查不签发权限，正常读取仍须完成授权和 `audit_status` 的业务判定。
- [x] 复跑新测试和 `tests/test_reconciliation.py tests/test_trend_scope.py`。同值重采、换回执、错误基准均不能回退成首次未核。记录额外产品查询为 0。

## QP-34 · 旧追问与旧确认统一失效

**文件**　修改 `src/quantpact/chat.py`、`src/quantpact/web.py`，新增 `tests/test_audit_turns.py`。沿用 `assistant.py` 的意图和裁剪逻辑。页面绑定在 QP-35 接入浏览器。

- [x] 写 `test_old_turn_confirm_and_why_stop`、`test_recheck_during_classification_or_fetch`、`test_same_run_cross_day_and_revocation`。分别在模型返回前、最后一次取数后切换核对记录。旧操作断言 `assert reply["state"] == "stop" and reply["code"] == "audit_changed"`，`assert not {"facts","confirm","turn","digest","provenance"} & reply.keys()`。先运行 `uv run --locked pytest -q tests/test_audit_turns.py` 复现旧答案仍可继续。
- [x] 给 `Turns.put` 和 `Turns.get` 加关键字 `binding: AuditBinding | None = None`，与原 session、sample、selected、有效期及确认一次性消费共同校验。预览和回答分别固定当时身份。所有旧入口含 why 在解释前检查。任何路径都不把旧句子用作新答案。普通样例维持现状。
- [x] 为 `Question` 增加可选 `view: str | None`。由 `web.create_app` 向 `assistant_router(service, model, *, validate_view=None)` 注入只读回调 `validate_view(token: str, day: str, session: object, binding: AuditBinding) -> bool`，复用现有下载票据的有效期、会话、日期和核对绑定，禁止用它读取原报告。传入 view 而无校验函数时拒绝。带 view 的首次问题也要检查。无 view 的既有直接调用按当前依据新建，携带旧 turn 或 confirm 时始终检查已保存的绑定。杜绝省略 view 绕过旧会话校验。
- [x] 只用服务端本地身份作早期失效判断，不提前透露业务结论。模拟分类返回 `why` 时也须先复查再调用 `resolve`，防止提前返回旧原因。模型返回后、完整读取并退出 `service.use` 后再次核验当前回执、会话与核对身份。变更时只提示“核对依据已变化，请重新打开复盘后再提问。”真实授权或读取失败沿用原拒绝和会话失效。正常局部拒答不能清空有效行情票据。
- [x] 复跑新测试和 `tests/test_assistant.py tests/test_trend_citations.py tests/test_participants.py`。同次跨日期允许上涨比较，涉及 02-13 仍整段拒绝。交数契的内容仅为“同次、变更、缺失、中断、重试”五类状态、处理动作及调用成本。

## QP-35 · 页面、助手与报告说明所用依据

**文件**　修改 `src/quantpact/web.py`、`src/quantpact/report.py`、`src/quantpact/templates/daily.html`、`src/quantpact/templates/assistant.html`、`src/quantpact/static/assistant.js`，必要时调整 `src/quantpact/static/charts.js`。新增 `tests/test_audit_views.py`。更新 `docs/workbench.md`、`docs/assistant.md` 和 `docs/live-pilot.md`。

- [x] 接收 DP-Q11 一次成功交付和失败不混用的判断表。写 `test_view_recheck_requires_reload`、`test_export_identifies_run_and_scope`、`test_two_tabs_and_fresh_download`。运行 `uv run --locked pytest -q tests/test_audit_views.py`，先验证旧报告未标注运行号。新测试在两次同结论重核前后分别断言 `assert prior.run in first.text and current.run in second.text and prior.run not in second.text`。
- [x] 仅 MOCK20 在页面附上不透明 view，助手每次提交都带上。检测 `audit_changed` 时清除旧消息、确认和可引用的图表与下载入口，显示重新载入按钮。重置对话不解除限制。用户主动重新打开所选日期和区间，再发新问题。浏览器返回缓存页面时重新加载。禁止自动重发问题。明确静置页面及已下载文件不会被远程撤回。
- [x] 给 `markdown` 增加可选关键字 `audit_note: str = ""`。页面、已授权回答和 Markdown 对齐生成时的回执及核对标识。对外展示经校验的运行号与回执摘要，服务端比较完整身份。身份不能当作下载票据或查询参数。区分“尚未抽查”“本次仅当日行情”“本次六项可引用”和原旧版限制。文件注明重新核对后须重新导出，不把生成时可用表述为永久有效。不得写入票据、路径或受限追踪。原票据重核后仍返回 409，独立下载按当前状态重新核验。
- [x] 运行新测试和 `tests/test_web.py tests/test_comparison.py tests/test_revision_diagnosis.py tests/test_audit_turns.py`。Chrome 320、1440 像素各验首次核对、同结论重核、确认途中重核、双标签、重置、后退返回、直接冲突、损坏、重采、恢复共 20 项。检查原始响应、历史 JSON 和 Markdown。恢复当前不得释放旧批次对照。

## QP-36 · 用相同任务量化改善并收尾

**文件**　修改 `tools/benchmark.py`、`tests/test_benchmark.py`、`docs/acceptance.md`、`docs/datumpact.md`、`docs/roadmap.md` 和 `docs/STATUS.md`。

- [x] 写 `test_audit_turn_budget`，向 `verify_audit_turns(events: list[dict]) -> None`注入一次过期答复带值、同次误拒、签发旧确认、重复取数，均须引发 `ValueError`。先运行 `uv run --locked pytest -q tests/test_benchmark.py` 见失败，再实现 `async def measure_audit_turns() -> None` 和 `--audit-turns`。
- [x] 用 `phase`、`action`、`state`、`facts_count`、`has_confirm`、`rest`、`mcp` 记录每个测试操作。逐场景校验必需事件，缺失或重复也要失败。断言 `assert all(e["mcp"] == 0 for e in events if e["phase"] == "stale" and e["action"] in ("previous", "confirm"))`。
- [x] 运行 `uv run --locked python tools/benchmark.py --audit-turns`。按 QP-33 每组三次切换，重建三个独立目录。旧 previous、confirm、why、页面首次提问分别 9/9 停止，旧下载 9/9 返回 409。预先已过期的追问与确认合计 MCP 由每对 8 次降到 0。中途变化单列已发请求，交付 0 条事实。重载后概览四项、上涨两项、受限均线停止、合法下载四条追踪各 9/9。对照同次正常操作误拒 0。
- [x] 再跑 `uv run --locked python tools/benchmark.py --trend-scope` 和 `uv run --locked python tools/benchmark.py --output var/round7.json`。保留第六轮 39 个受限日零误用和 39 次安全问答可用。初访/重访 REST 30/6，核对 60，显式重放 252，正常路径额外业务查询 0。125/125 窗口正确，默认五日 P95 小于 2 秒。与 30.23 ms 同机对照，明显回退时分段复测。另用开工时第六轮 Runtime 副本复验。
- [x] 应用先顺序运行 `uv sync --locked`、`uv run --locked pytest -q`、`uv run --locked python tools/acceptance.py`，本地和干净安装保留 235 项及新增测试，双协议四组通过。再由数契独立全量验收。双方按开工差异统一评审一次，问题先复现再修复，重跑受影响仓全量。
- [x] 按[交付记录模板](../../datumpact.md#交付记录模板)回写误续、误拒、调用、耗时、人工步骤、代码量、独立消费者和采用结论。若无法判断同次，停用受影响的旧操作，保留重新打开后重新授权的单次查询，禁止静默沿用。

## QP-09 · 真实试点单列

- [ ] D1 复查凭据、用途、配额、存储、留存、重放与独立交易资料。仅在授权齐备后按[试点手册](../../live-pilot.md#如何验收)核对至少 20 日、120 值、240 个双协议追踪和五日独立复算。未就绪则标记未验，模拟结论不得扩展到真实行情。
