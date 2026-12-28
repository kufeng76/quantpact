# QuantPact 第八轮协同研发计划 · 从可信复盘到《每日市场观察》

> 已按单一主线顺序实施并统一评审一次，修复及全量复验见[交付记录](../../STATUS.md#2026-12-22--第八轮协同研发结果)。未勾选项仍待外部条件。

**目标**　让作者从一次已核对的本池复盘生成可人工审校的模拟日稿，能核对每个分母，在依据变化后停止旧稿导出，同时保留私人研究报告。

**架构**　复用第七轮的回执、核对身份、工作区会话及页面票据。服务端重新授权后，先校验六项原始响应，再按日期裁剪，最后从允许字段生成图、文和本机审校依据。独立验证数契订单说明，跨仓只交换判断和成本。

**技术栈**　QuantPact 0.1.0a1、同级 DatumPact Runtime 0.2.0a2 本地源码，Python 3.11+、uv、FastAPI、Jinja2、原生 JS/CSS、pytest、Chrome。

**依据**　[产品战略](../../PRODUCT_STRATEGY.md#内容与研究标准) · [研发优先级](../../roadmap.md#研发优先级与投入) · [协作流程](../../datumpact.md#每轮协作流程) · [第七轮结果](../../STATUS.md#2026-12-22--第七轮协同研发结果) · [起点实测](../../STATUS.md#2026-12-22--第八轮计划与起点复查) · 数契分计划（历史路径 `datumpact/docs/superpowers/plans/2026-12-22-datumpact-round-8.md`）

## 全局约束

- 本轮只做一篇单日、单池、已结束自然日的本机模板稿。仅 `rehearsal` 的 MOCK20 可生成，标题和导出都写明“模拟数据 · 仅供演练 · 未获公开使用授权”。禁止接入公众号后台、发布、上传、自动交易或将私人内容送给模型。
- 保留原看板、问答、私人 Markdown、对照和诊断。新入口严格限制在当日属于五日独立抽查且可引用的范围。已有核对编号不代表当日已抽查。不可通过缩短区间绕过看板整段阻断。
- 本轮用固定模板和一张可读图验证事实。自由生成、微信排版、周报、情绪评分、个股推荐和新增行情产品另行评估。真实行情、真实模型、作者用时和读者反馈分别记录，未测不推断。
- 每项先记录失败，再做最小实现，定向回归通过才交接。保留前七轮成果。每仓记录分支、基点或文件清单、源码来源、Python、锁文件和差异。未获授权不提交、不推送、不发布、不联系他人。

## 重点复核

| 输入或故障 | 应有行为 |
|---|---|
| 个人能查真行情，但公开用途未核、已过期或只允许文字 | QP-37 不生成真实稿，前端选项不能授权 |
| 14/20 与 13/19 分母互换、确认零值、零分母 | QP-38 数字及口径严格对应，未定义比例不补零 |
| 所选日未抽查、旧版、直接争议或均线历史受限 | QP-38、39 分开判断，受限图、正文、隐藏字段和导出均无均线事实 |
| 两标签互换审稿凭据、同结论重核、最后一项取数时撤权 | QP-39 旧确认无效，清除预览，不导出旧稿或半稿 |
| 私人追踪、笔记或个股标识进入正文、附件或页面脚本 | QP-39、40 按允许字段生成，原私人报告仍能查证 |

---

## 联合排期

一名实施者预计 10 个工作日，D1 自计划获准起算。外部等待单列。按下表从上到下交接。预计应用约 7 人日，其中内容生产 5、个人研究 2，数契约 2 人日，联合评审和修复预留 1 人日。结束按实际工时复盘。

| 时间 | 顺序 | 交接物 |
|---|---|---|
| D1 | 数契 DP-TR1 → 应用 QP-09、QP-37 | 试用与社区复核、分用途凭证清单、开工实测 |
| D2–D3 | 应用 QP-37 → QP-38 | 私人报告基线、完整与受限事实、错用分母反例 |
| D4–D5 前段 | 数契 DP-Q12-A → DP-Q12-B | 六组合成订单的范围摘要、拒绝与成本对照 |
| D5 后段–D8 | 应用 QP-39 → QP-40 | 图文预览、逐项审校、模拟稿导出、对照实验 |
| D9 | 应用 QP-40 → 数契独立验收 | 两仓先后全量、成本与回退结论 |
| D10 | 一次统一评审 → 修复 → 复验 | 问题先复现，再修复，重跑受影响仓全量，分别回写 |

### QP-37 · 用途与起点

**文件**　新增 `docs/editorial.md`、`src/quantpact/editorial.py`、`tests/test_editorial.py`，更新 `docs/live-pilot.md`、`docs/STATUS.md`。使用 `pilot.Pilot`、`business_checks.AuditStatus` 和 `participants.DAYS`。

- [x] `uv sync --locked`。按[起点实测](../../STATUS.md#2026-12-22--第八轮计划与起点复查)复现原版及停牌互换版 2025-03-04。用相同的标题、数据段、占比、口径、来源、限制、图表要求，从私人报告手工整理样稿。逐项记手抄、重算、删除内部字段、制图、查证次数。无人试写则仅记录结构差异。
- [x] 建立用途表，逐项记录来源、使用人、凭证位置、个人查询、存储留存、重放、原值/衍生统计/图表/文字的公开渠道、署名、有效期及核实日期。状态分已核可、禁止、待核、过期。只存脱敏结论，凭证留仓外。技术通过不能改变用途状态。
- [x] 写 `test_scope_requires_current_checked_mock_day` 和 `test_private_access_does_not_enable_public_use`。断言 `draft_scope(pilot, day, status) == "full"` 或 `"market"`。PILOT20、普通样例、缺批次、未核、旧版、过期、固定旧批次、未抽查日和直接冲突均 `pytest.raises(Invalid)`。运行 `uv run --locked pytest -q tests/test_editorial.py`，先见入口缺失。
- [x] 实现 `draft_scope(pilot: Pilot, day: str, status: AuditStatus) -> Literal["full", "market"]`。仅接受服务端当前有效身份和本日 `audit_status(pilot, day, days=[day])`。须有有效运行号、`day in DAYS`、本日无阻断。`match` 还要核实 `day in status.checked`，`limited` 按本日依赖仅准行情，不能因该状态的 `checked` 为空而误拒已抽查的 03-04。拒绝其他状态。公开传播本轮无启用开关。
- [x] 复跑上述测试及 `tests/test_audit_binding.py tests/test_pilot.py`。首要验收为真实和未知用途出稿 0，原有私人复盘无退化。

### QP-38 · 一份事实供作者复核和图文使用

**文件**　继续修改 `src/quantpact/editorial.py` 与 `tests/test_editorial.py`，复用 `citation_view.project_report`、`report.percent`、`report.pct` 和 `evidence.PRODUCTS`。不从 Markdown 反解析数据。

- [x] 先写 `test_two_denominators`、`test_zero_and_missing_are_distinct`、`test_market_only_drops_trend_everywhere`、`test_claim_source_mismatch`。运行 `uv run --locked pytest -q tests/test_editorial.py`，确认新增断言失败。
- [x] 定义冻结的 `Measure(key: str, numerator: int, denominator: int, percent: float | None)`、`Observation(day: str, pool: str, scope: str, counts: tuple[int, ...], measures: tuple[Measure, ...])`。实现 `build_observation(view: ReportView, scope: str) -> Observation`。仅接受日期、池、版本、快照一致的已校验事实，核对产品顺序、唯一性、状态、非负整数、合计、分子上限及原比例。四项受限用 `view.facts`，不复制 `view.counts` 尾部占位值。`measures` 按 `advance`、`ma20` 顺序，受限时只保留前者。作者区由本次已裁剪的事实按相同键关联产品和依据，正文对象不持有原始响应。
- [x] 实现 `render_draft(item: Observation) -> str`。模板固定为模拟标记、日期与本池、涨跌平分布、比例及分式、口径、来源、范围和重新核对后须重制的说明。只输出已知字段，不写追踪、回执、运行号、私有文本、个股、收益预测或原因推断。受限时说明仅含当日行情。私人 `report.markdown` 保持原样。
- [x] 断言 `assert full.measures == (Measure("advance", 14, 20, 70.0), Measure("ma20", 13, 19, 68.4))`、`assert market.measures == full.measures[:1]`、`assert "13/19" not in render_draft(market)`。对调分母、混入异日或异版本事实都要失败。运行 `uv run --locked pytest -q tests/test_editorial.py tests/test_report.py tests/test_trend_citations.py`。用独立手算表核对下列期望，交数契的仅为“分子、分母、范围、拒绝、同次”的脱敏对照规则。

| 输入 | 核对预期 |
|---|---|
| 原版 2025-03-04 | `counts == (20,14,3,3,19,13)`，上涨 14/20 = 70.0%，站上 MA20 为 13/19 = 68.4% |
| 互换版同日 | `counts == (20,14,3,3)`，仅 14/20，不能推导或显示 13/19 |
| 互换版 02-13、修订版 03-04、未抽查的 02-20 | 无稿件。后者仍可按第七轮规则私人复盘 |
| 合成单测 0/5、0/0、缺项 | 依次为 0.0%、未定义且不绘比例、拒绝。与实际抽查样本分列 |

### QP-39 · 看板、审校与模拟稿导出

**文件**　修改 `src/quantpact/web.py`、`templates/daily.html`、`static/workbench.css`（后两项均相对 `src/quantpact/`）。新增 `src/quantpact/templates/draft.html`、`src/quantpact/static/draft.js`、`tests/test_editorial_web.py`。沿用第七轮票据、`Workspace.use`、`validate_citations`、`audit_binding` 和 `project_report`。

- [x] 接收 DP-Q12 的范围对照，独立决定应用行为。先写 `test_private_and_draft_are_separate`、`test_review_bound_to_view_and_run`、`test_recheck_or_revoke_during_export`、`test_no_hidden_restricted_data`。运行 `uv run --locked pytest -q tests/test_editorial_web.py`，先见入口缺失。
- [x] 在有效 MOCK20 页面提供“预览模拟日稿”。新增 `POST /draft/preview`，仅收 JSON 字段 `view: str`，值为现有页面票据。服务端从已签发票据取日期和会话，核对有效期、原回执及本次运行。仅在活跃会话重取当日六项，完成授权、快照、质量、已保存报告一致性和引用核验，退出工作区后复核身份。合格时返回 `200`，使用 QP-38 的同一对象渲染正文和一张带数值、分母、文本替代的比例条形图。
- [x] 作者核查区单独显示当日来源说明、口径、分子分母、回执摘要和核对编号。为本次预览签发短期不透明 `review`，服务端关联原票据、会话、完整身份、事实与稿件摘要，有效期至多 5 分钟且不超过原票据，最多保留 64 份。预览不接受自填数字、稿件、权限或核对编号。
- [x] 新增 `POST /draft/export`。仅收 JSON 字段 `view: str`、`review: str` 和作者主动确认的日期范围 `scope_ok`、数字口径 `figures_ok`、模拟用途 `usage_ok`，三项须为严格布尔真值，默认未选。禁止额外字段。确认一次性消费，重复或跨标签错配拒绝。按预览相同路径重新验证并比对，成功只下载 UTF-8 Markdown 模拟稿，保留分式和图的等价文字。原导出仍为私人带证据版。新响应 `Cache-Control: no-store`，无外部资源。
- [x] 无票、无效确认、过期、重核、重采、撤权、损坏、正文错配均无稿件。格式错误 422，业务拒绝 409，服务失败 503，不回显传入值。失效时清除旧稿与下载入口，返回缓存页也要重新验证，不自动提交。检查原始响应、DOM、隐藏字段、脚本与下载，审校凭据只用于本机交互。主动确认只用于演练。
- [x] `uv run --locked pytest -q tests/test_editorial_web.py tests/test_audit_views.py tests/test_audit_turns.py tests/test_web.py`。Chrome 320、1440 像素各验完整、仅行情、未抽查、直接冲突、未确认、双标签错配、同结论重核、后退、撤权、恢复共 20 项。旧私人流程和原 24 项场景另验。

### QP-40 · 收益、兼容和采用决定

**文件**　修改 `tools/benchmark.py`、`tests/test_benchmark.py`、`docs/acceptance.md`、`docs/editorial.md`、`docs/workbench.md`、`docs/datumpact.md`、`docs/roadmap.md` 和 `docs/STATUS.md`。

- [x] 先写 `test_editorial_gate`，让缺失、重复、分母错误、泄露、旧稿成功、重复取数、合法稿被拒分别抛 `ValueError`。运行 `uv run --locked pytest -q tests/test_benchmark.py` 见失败。实现 `verify_editorial(events: list[dict]) -> None` 与 `async def measure_editorial() -> None`，增加 `--editorial`。每次操作记录目录序号、场景、动作、状态、可见项数、分式校验、泄露项数、REST/MCP 次数、毫秒，禁止记录原凭据和私人正文。
- [x] `uv run --locked python tools/benchmark.py --editorial`。三个独立目录各跑原版、互换、同结论重核、修订冲突和恢复。每组 03-04 原版/恢复各一篇完整稿、互换一篇行情稿，合计 9/9。每组另测未抽查、直接冲突、修订冲突、旧确认、跨票、撤权，合计拒绝 18/18。途中重核单独计已发请求，交付 0。原始数字、分母与范围正确率 100%，受限及私有内容泄露 0。
- [x] 分别计初访、预览、审校导出、重试成本。原五日初访/重访 REST 30/6，单次预览和导出各 6 REST、0 MCP，图文渲染额外查询 0。相对直接私人导出多一次 6 项复核，独立披露。对照 QP-37 的三组手工整理，目标为自动稿数字转录 0 次，作者能逐项核对。人时实测须同一作者、相同素材、交替先后顺序。无人参与则不报节省比例。
- [x] 按 `trial`、`scenario`、`action` 唯一定位事件，记录 `status`、`facts_count`、`ratios_ok`、`leaks`、`rest`、`mcp`、`ms`。将每组 3 次合格导出和 6 次拒绝作为独立尝试，每次从新票据开始。先生成修订前的确认再重核，另以同一批次两个页面组成跨票尝试。无入口的冲突页面验证其无票且直接请求仍不能出稿，不能用伪造票据代替对冲突本身的测试。
- [x] 顺序运行 `uv run --locked python tools/benchmark.py --audit-turns`、`--trend-scope`、`--output var/round8.json`，后两者沿用同一命令前缀。保留旧操作五类各 9/9 停止、误拒 0/36、39 日范围无退化、核对 60、显式排查 252、125/125 窗口和 4434 次 REST。默认五日 P95 小于 2 秒，对照上轮三组中位 27.75 ms，明显波动时三组同机交替复测。另用开工 Runtime 独立副本复跑稿件及第七轮切换。
- [x] 应用先执行 `uv sync --locked`、`uv run --locked pytest -q`、`uv run --locked python tools/acceptance.py` 和 `git diff --check`。本地和干净安装保留 249 项及新增测试、双协议四组。随后数契独立全量。对两仓开工差异统一评审一次，发现问题先复现再修复，受影响仓重跑全量。
- [x] 按[交付记录模板](../../datumpact.md#交付记录模板)记录内容与研究实际工时、人工步骤、调用与耗时、改动量、独立消费者、误拒和错引。正确性及隔离达标才保留本机模拟稿。否则停用新入口，保留原私人报告。无人工样本时只确认工程结果，公开用途仍单列。

### QP-09 · 外部条件单列

- [ ] 取得相应用途授权和独立资料后，按[试点手册](../../live-pilot.md#如何验收)另验至少 20 个交易日、120 个值、240 个双协议追踪和五日独立复算。公开传播凭证逐项另核。条件不足保持未验，不影响上述模拟研发，不自动切换到真实稿件或外发。
