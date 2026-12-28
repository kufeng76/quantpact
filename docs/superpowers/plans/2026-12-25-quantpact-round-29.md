# QuantPact R29 · DeepSeek Harness 每日图文研发计划

> **执行方式**　实施时按勾选项推进。单会话使用 `superpowers:executing-plans`。仅在用户明确选择分任务委派时使用 `superpowers:subagent-driven-development`。每项以失败测试、最小实现、验证、提交为单位。

**目标**　每天从已就绪行情出发，在 DeepSeek Harness（DSH）完成选题、深度研究、文章、封面、内图、复核及修改。作者确认后，将经过核验的同一版本存入公众号草稿箱。

**架构**　由 QuantPact 本机任务控制器维护批次、授权、证据和稿件版本。DSH 负责选题表达、写作和会话内预览。图表及不同交付格式共用结构化文章，公众号连接器独立于模型和研究容器。

**技术栈**　沿用 Python ≥3.11、uv、Pydantic 2、Decimal、SQLite、Pillow、httpx、keyring、pytest、Node、MCP stdio、DSH Cordis 插件。可选自主研究使用现有 Python 3.13 隔离镜像。

**产品规格**　[作者体验、编辑标准、权限与验收量表](../../product-r29.md)　｜　2026-12-25 规划稿，执行状态和未通过项见[阶段验收](../../phase-acceptance-r29.md)。

**研发状态**　独立开发仓库已经完成 17 项的代码、测试或试用准备。勾选表示该项工程步骤已执行。涉及真实模型达标、桌面、渠道、作者签收或多日试用的组合检查保留未勾选。当前正式分支为已验收 R28，R29 仍是隔离候选。

## 全局约束

- **先完成 R28 的独立验收和合入决策。** 拟定计划时正式分支 `codex/qp-01-02` 在 `7c86fe4`，R28 候选在 `3861e36`。先将需要保留的桌面预设和启动流程整理成可复建的模板或文档，剔除绝对路径、凭据及本机授权。核查 `docs/delivery-r28.md` 验收单。若 R28 变更未获合入，先修正基线计划，不从 R27 假设已具备 R28 接口。
- R29 开始时仅在正式仓库执行 `python3 tools/dev_copies.py create round-29`。开发位置 `~/code/quantpact-dev/round-29/quantpact/`，分支 `codex/round-29`。对照位置 `../quantpact-control/` 固定同一正式提交。先将本计划及配套规格按相对路径带入开发仓库。禁止改正式数据、配置、调度或启用第二个采集器。
- 两副本各自独立虚拟环境、空凭据后端、临时 HOME、DSH_HOME 和 TMPDIR，全部落在相应副本内。只用合成批次、模拟微信端和隔离 DSH profile。禁带真实数据、个人稿、令牌与长期保留文件。正式试用另用经确认的稳定安装路径，研发副本不得用作长期安装。
- 首发单人、单公众号、macOS、中文 A 股。市场数据最多 24 个有效观测。自主研究每次最多 60 秒、累计最多 10 次及 300 秒，预留复跑预算。禁止模型创建授权、读取凭据、给自己签名、执行通用终端命令或发布。标准研究配方无需 Docker。
- 仅通过受限 DSH 会话交互，公众号写入由可信用户动作触发。模型输出不接受任意 HTML、文件路径、链接、凭据和图片数据。禁止修改旧 `article26` 文档含义或降低现有读者稿授权条件。
- 现有四技能、十一工具、标准查询及 8788 工作台应保留兼容性。新工具只注册在日常创作模式。原 MCP 单调用 90 秒，控制器须异步分段，不挂住一次工具调用等待整篇完成。

## 评审重点

| 最易遗漏的情形 | 必须观察到的结果 | 对应用例 |
|---|---|---|
| 机器睡醒后同一批次被提醒、助手和用户同时触发 | 同一任务、同一预算、一份初稿 | 04、13 |
| 研究完成到确认之间出现修订或标题被改 | 冻结旧稿，旧确认失效，禁止新旧混用 | 08、12、14 |
| MA20 比率与全量上涨率表面相似，实际分母不同 | 逐项绑定分母，图文一致，不做偷换 | 06、07、09 |
| 模型把个人信息、隐藏指令或本机路径写入封面/图注 | 非正文也拦截，私人包和读者包完全隔离 | 03、08、10 |
| 微信已收稿但回执丢失，作者又点确认 | 进入待核对，能证明已有稿才回填，不盲重发 | 14、15 |

---

## 里程碑与投入估算

单人研发、沿用现有依赖。下列为工程日估算，含定向测试，未计平台申请、等待真实交易日和外部接口变化。每段保留可独立运行的交付物。

| 阶段 | 任务 | 工程日 | 决策与验收 |
|---|---|---:|---|
| A　先验证最短路径 | 01–02 | 2–3 | 真实桌面内能看一篇带图样刊，记录后台与草稿能力边界 |
| B　可复用的研究 | 03–07 | 5–7 | 同一合成批次能自动选题、研究、输出可复算证据 |
| C　可阅读的成稿 | 08–10 | 4–6 | 由同一份证据生成封面、三幅内图、完整正文及交付包 |
| D　会话内日用 | 11–13 | 4–6 | 一句话改稿、看图、恢复，数据事件自动准备，验 L1、L2 |
| E　草稿交付 | 14–15 | 3–5 | 授权账号一次确认，图文入草稿箱，验 L3 |
| F　回归与试用 | 16–17 | 3–4 | 双副本对照、盲评、稳定安装、真实运行记录和回退演练 |
| **合计** | **17 项** | **21–31** | 另观察至少 5 个合格交易日和 2 个休市场景 |

**优先序**　01 → 02 → 03 → 04 → 05 → 06 → 07 → 08 → 09 → 10 → 11 → 12 → 13 → 14 → 15 → 16 → 17。若 A 显示账号暂不支持，保留 E 的本机模拟与恢复设计，但真实交付结论为待验。工期受限先推迟自主添加新研究配方、风格自动学习和多套主题，保留完整的单篇链路。

## 代码布局与数据契约

路径相对 R29 开发仓库。下文 `Q/` 表示 `src/quantpact/`，`P/` 表示 `plugins/deepseek-harness/quantpact/`。文件清单用“新增、改动、复用”区分，复用文件不必改动。

| 边界 | 文件 | 责任 |
|---|---|---|
| 安装和宿主 | `tools/build_dsh_plugin.py`、`P/cordis.patch.yml`、`P/skills/daily-article/SKILL.md`、`P/ui/` | 独立模式、会话触发、卡片、作者确认 |
| 控制器 | `Q/daily_types.py`、`daily_policy.py`、`daily_jobs.py`、`daily_events.py` | 类型、用户授权、续做、去重、事件 |
| 研究 | `Q/daily_topics.py`、`daily_recipes.py`、`daily_check.py`、`daily_evidence.py` | 选题、主算、独立对照、事实目录 |
| 编辑交付 | `Q/daily_article.py`、`daily_images.py`、`daily_render.py`、`daily_versions.py` | 文章模型、制图、导出、改稿冻结 |
| 对外适配 | `Q/daily_mcp.py`、`daily_approval.py`、`wechat_drafts.py` | 模型受限动作、真人确认、账号草稿传输 |
| 实测 | `evaluations/r29/`、`docs/phase-acceptance-r29.md`、`docs/daily-r29.md` | 评测样本、运行记录、使用及恢复手册 |

**契约先行**　下列类型均为严格模型，拒绝额外键。内部存储和对模型的精简视图分开。模型只见已授权汇总、短引用、工具允许的下一步和正文，不见配置根目录、授权句柄或永久凭据。

- `IssueKey(account_alias, column, issue_day, edition, as_of, batch_digest)`。日期为上海当地 ISO 日期，`edition` 取 daily、weekly、explain。`issue_day` 可与休市稿事实截止日 `as_of` 不同。`batch_digest` 为完整 64 位摘要。`job_id` 是内部任务标识，`revision` 为单调递增的文章版本。
- `Topic(id, question, recipe, score, reasons, required_facts, contrast)`。候选必须对应正式配方。`Evidence(issue, topic, facts, series, checks)` 中每个 `Fact` 包含 `id, value, unit, scale, as_of, scope, numerator, denominator, source, comparison, status`。精确值使用十进制字符串，分子分母只在适用时填写。`status` 为 verified、missing、conflict。非 verified 不产生正文数字。
- `Article29(schema_id="article29", title, alternatives, summary, blocks, cover, chart_specs, evidence_digest, style_version)`。段落、标题、图注采用可验证引用 `{{fact_id}}`。`block_id` 稳定。图表只引用序列编号。内嵌数字只在渲染时替换。`Bundle(revision, content_hash, public_files, private_manifest)` 两类内容分开落盘。
- `JobView(job_id, revision, state, progress, reason, next_actions)`。正常状态 `waiting → researching → composing → checking → ready → syncing → saved_draft`。分支 `private_only / paused / stale / blocked / sync_unknown / cancelled`。无确认不得进入 syncing。`saved_draft` 仅指存入草稿箱，永远不显示为已发表。
- 运行时私有根目录由应用注入，建议 `~/.local/share/quantpact/daily/`。任务账本用 SQLite 事务、唯一键、执行租约和到期恢复。版本文件先写临时目录，校验后原子改名。过期授权不续期，禁止重开预算。封面、正文、图注、图像内容、账号、批次或许可变化使原确认失效。

### 单次请求如何走完全部阶段

1. 本机控制器检查数据和权限后返回任务状态，先完成排名、主算、独立核对。DSH 从受限证据视图获得主问题、引用词典和必需对照。后台自动化与用户手动发起走同一个入口，作者随时可以打开当日任务。
2. `daily_submit(job_id, revision, stage, payload)` 只接收 outline、copy、critique、repair 四种阶段，校验预期状态与请求编号。DSH 只在有必要时调用模型，每篇常规三轮、最多两轮定向修复。审校使用独立受限上下文，只给已许可的事实和当版稿。若宿主无法隔离审稿上下文，标记人工待核，不能声称独立审校。宿主重试共用同一预算，重复响应直接复用。额度用尽保留进度。
3. 账本每次仅允许一个执行者推进。模型只提交结构化段落、引用和图意。程序校验、出图和排版完成后，`daily_view(job_id, revision)` 提供分段可读内容和受控图像句柄，宿主在本机取图。将传给模型的工具结果和用户看到的图片分开。若实际宿主会自动把图片回传远端，必须先验证许可，否则禁用该路径。
4. 局部修订重新走受影响的验证。真人点击确认进入独立连接器，禁止注册 `approve`、`upload` 或 `publish` 等模型工具。每步超时、失败原因和预算在同一会话可查。工作台仍可独立使用，不作为 R29 的必经依赖。

## 开发准备与单项验证

以下命令仅在基线满足后使用。两个副本分别建立隔离环境，不在正式环境执行测试。阶段命令中的 `python` 指对应副本虚拟环境。

```sh
set -eu
mkdir -p var/home var/tmp var/dsh
unset TUSHARE_TOKEN TUSHARE_PRO_TOKEN OPENAI_API_KEY DEEPSEEK_API_KEY
export HOME="$PWD/var/home" TMPDIR="$PWD/var/tmp" DSH_HOME="$PWD/var/dsh"
export PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
export PATH="$PWD/.venv/bin:$PATH"
uv sync --locked --extra mcp
uv pip check
```

每项提交前运行 `git diff --check` 和 `git diff --cached --check`，显式暂存该项源码、测试及所列文档，检查暂存清单，禁止加入 var、真实数据、密钥或宿主个人配置。所有测试名均为**待新增的约定**，下文短命令在仓库根目录执行。

### Task 01 · R29-01　冻结基线和还原安装

**文件**　改动 `tools/build_dsh_plugin.py`、`P/cordis.patch.yml`、`P/package.json`，新增 `docs/phase-acceptance-r29.md`。测试 `tests/test_r29_install.py`。

**接口**　`build_bundle(destination: Path, mode: str) -> Path` 接受 legacy 或 daily，保留原命令默认行为。

- [x] 先写 `test_rebuild_from_clean_source`。空目录构建两次到不同目的地，分别检查启动路径、预设、图标、技能目录均有效。拒绝覆盖，禁出现开发副本、个人配置和旧安装绝对路径。
- [x] 执行 `python -m pytest -q tests/test_r29_install.py::test_rebuild_from_clean_source`，确认因预期能力缺失而失败。
- [x] 在隔离 profile 记录两副本提交、依赖和已验收 R28 目录。对照模板与安装版，恢复可移植配置。daily 尚未验证的功能保持关闭。将计划及规格一同纳入开发仓库。
- [x] 执行 `python -m pytest -q tests/test_r29_install.py`，要求全部通过。再运行 `python -m pytest -q tests/test_dsh_bundle.py tests/test_mcp_server.py`。安装、停用、重启、卸载各一次，旧模式仍为 4 技能 11 工具。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-01 冻结 R28 对照并验证可重建安装"`。

### Task 02 · R29-02　最短样刊与外部可行性

**文件**　新增 `tools/probe_r29.py`、`P/ui/preview.ts`、`evaluations/r29/capabilities.md`。测试 `tests/test_r29_probe.py`。

**接口**　`probe(profile: Path) -> dict` 记录 desktop_version、inline_preview、trusted_action、resume_event、draft_access 及每项证据。取值 passed、failed、unverified。

- [x] 先写 `test_capability_needs_observed_receipt`。只有宿主安装成功、模拟账号成功或调用未返回时，相应实机能力必须为 unverified。
- [x] 执行 `python -m pytest -q tests/test_r29_probe.py::test_capability_needs_observed_receipt`，确认因预期能力缺失而失败。
- [ ] 构造一篇合成样刊和一张 PNG。查明宿主支持的 UI 扩展、模型不可伪造的点击、后台恢复方式和实际工具权限。记录 SDK、构建链和兼容矩阵。核对官方草稿和素材文档、账号资格、IP、限额和凭据要求。研发环境只接假端点。
- [ ] 执行 `python -m pytest -q tests/test_r29_probe.py`，要求全部通过。在隔离 DSH 桌面实看样刊，断网重开并检查回调。若不能内嵌，试原生消息图文。可信确认不可实现则关闭写入能力，不能用自然语言冒充点击。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-02 记录桌面图文与渠道能力实测"`。

### Task 03 · R29-03　首配、权限与个人写作偏好

**文件**　新增 `Q/daily_types.py`、`Q/daily_policy.py`、`P/ui/settings.ts`，复用 `Q/research_budget.py`。测试 `tests/test_daily_policy.py`。

**接口**　`allowed(policy, action: str, issue: IssueKey, now) -> bool`，`public_view(policy) -> dict`。支持本机研究、模型汇总、模型稿件、读者稿、各项传播用途、后台和指定账号草稿权限。

- [x] 先写 `test_revoked_scope_never_leaves_device`。未配置、过期、换模型、换账号、撤权后拒绝相应动作。对外视图不能包含私人范文、真实路径、口令或令牌。
- [x] 执行 `python -m pytest -q tests/test_daily_policy.py::test_revoked_scope_never_leaves_device`，确认因预期能力缺失而失败。
- [x] 实现严格契约及设置页，默认只用演练数据。将可编辑偏好与授权依据分开。账号密钥仅由本机 keyring 读取。每次模型请求、导出或上传前重新核查，拒绝模型更改授权。
- [x] 执行 `python -m pytest -q tests/test_daily_policy.py`，要求全部通过。实测撤销与暂停，检查 DSH 实际可见工具、消息和日志。未允许远程接收时不发送任何正式材料。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-03 按用途管理授权和风格偏好"`。

### Task 04 · R29-04　单日任务、断点和并发

**文件**　新增 `Q/daily_jobs.py`，复用 `Q/research_api.py`、`Q/market_revisions.py`。测试 `tests/test_daily_jobs.py`。

**接口**　`ensure_job(root, issue: IssueKey) -> JobView`，`advance(job_id, expected_state, revision, event) -> JobView`。

- [x] 先写 `test_race_sleep_and_revision`。同时投递三次再模拟崩溃，断言同一 job_id、一次预算扣减、一个工作版本。相同日不同批次标旧稿 stale。
- [x] 执行 `python -m pytest -q tests/test_daily_jobs.py::test_race_sleep_and_revision`，确认因预期能力缺失而失败。
- [x] 按 issue 唯一键和事务租约领取步骤。记录每步输入、校验和、输出及消耗。恢复时先校验已有结果，不能重放不明外部写入。逐步比对批次，任务取消先清理所属资源。
- [x] 执行 `python -m pytest -q tests/test_daily_jobs.py`，要求全部通过。补测无数据、过期租约、磁盘不足、跨日重开和两用户请求互不接管。状态查询不触发采集。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-04 实现可恢复且不重复的日稿任务"`。

### Task 05 · R29-05　自动选一个有证据的问题

**文件**　新增 `Q/daily_topics.py`、`evaluations/r29/topics.json`，复用 `Q/research_api.py`、`Q/figures.py`。测试 `tests/test_daily_topics.py`。

**接口**　`rank(snapshot, history, prefs) -> list[Topic]`。按产品规格的六类题型、权重、70 分线及近期去重执行。

- [x] 先写 `test_novelty_never_overrides_missing_contrast`。近三期相同主题且无反转时跳过。缺对照即使其余满分仍排除。相同分按证据、题型 ID 排序。
- [x] 执行 `python -m pytest -q tests/test_daily_topics.py::test_novelty_never_overrides_missing_contrast`，确认因预期能力缺失而失败。
- [x] 变化用近 20 期可比绝对变化的经验百分位，少于 5 个比较时记零。证据看可用附加核验占比，新颖度用 1 减最近十稿同类占比，相关性按偏好取 1/0.7/0，可读性按三个不重复有效图位覆盖率计。无偏好默认 0.7，无历史默认新颖度 1。输出前三与内部淘汰原因。
- [x] 执行 `python -m pytest -q tests/test_daily_topics.py`，要求全部通过。用平淡日、普涨、放量背离、板块分化、无可写题、方向反转固定案例验证首选及备选，验证同输入排名稳定。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-05 按证据和差异化自动选题"`。

### Task 06 · R29-06　本机深度研究与独立计算

**文件**　新增 `Q/daily_recipes.py`、`Q/daily_check.py`，复用 `Q/research_audit.py`、`Q/research_verify.py`、`Q/market_boards.py`。测试 `tests/test_daily_recipes.py`。

**接口**　`compute(issue, topic, snapshot) -> dict` 与 `recheck(issue, topic, rows) -> dict` 独立取数对比。每项产主证据、反例检索、敏感性对照和来源。

- [x] 先写 `test_denominators_ties_and_last_event`。构造 20 期 19 对，末期触发无后续，10 只中 MA20 有效 7 只站上 4 只，必须显示 4/7。测试成交剔除并列及样本同量换股。
- [x] 执行 `python -m pytest -q tests/test_daily_recipes.py::test_denominators_ties_and_last_event`，确认因预期能力缺失而失败。
- [x] 覆盖规格表全部题型。本机主算使用既有研究接口。独立路径从同批只读原始行重算，不调用主算。休市教材复用核准配方。将未覆盖的研究标 unsupported，严禁把验收模式的固定主题套给其他题。
- [x] 执行 `python -m pytest -q tests/test_daily_recipes.py`，要求全部通过。逐题注入分母错一位、单位误差和日期越界，主算与独立核算必须不一致。附上每个题型至少一个手算基准。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-06 独立验证六类问题和必要反例"`。

### Task 07 · R29-07　研究复核、预算与证据目录

**文件**　新增 `Q/daily_evidence.py`，复用 `Q/research_budget.py`、`Q/research_verify.py`、`Q/research_report.py`。测试 `tests/test_daily_evidence.py`。

**接口**　`bind(issue, topic, primary, check, optional_run=None) -> Evidence`。自主结果额外要求原 attempt、matched、corroborated 和同批同题。

- [x] 先写 `test_replay_is_not_corroboration`。仅复跑相符、复核主题不符、预算不足、取复跑号冒充原号均拒绝相关结论。禁止把 MA20 合格未站上计作历史不足。
- [x] 执行 `python -m pytest -q tests/test_daily_evidence.py::test_replay_is_not_corroboration`，确认因预期能力缺失而失败。
- [x] 为每个可用值生成只读引用和系列。标准配方独立核对，研究增强仅使用已授权的同批 run，预留复跑。复用 R28 的授权、审计及读者稿要求，新增类型须有同等独立核算。收尾只关闭本人任务拥有的研究，保留核验记录。
- [x] 执行 `python -m pytest -q tests/test_daily_evidence.py`，要求全部通过。补跑 `python -m pytest -q tests/test_research_budget.py tests/test_research_verify.py tests/test_research_report.py`。Docker 离线时验证标准配方仍能完成，增强路径明确不可用。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-07 锁定事实引用和研究复核状态"`。


### Task 08 · R29-08　证据提纲、写作与逐句审校

**文件**　新增 `Q/daily_article.py`、`P/skills/daily-article/SKILL.md`，复用 `Q/studio_document.py` 的引用检查思路。测试 `tests/test_daily_article.py`。

**接口**　`validate_article(article: Article29, evidence: Evidence, policy) -> list[Finding]`。每条 Finding 记录 block_id、code、severity、修正依据。

- [x] 先写 `test_unsupported_claim_anywhere_blocks`。标题手写百分数、摘要方向写反、图注带路径、隐含荐股、伪造来源或把样本扩成全市场时，不允许状态 ready。
- [x] 执行 `python -m pytest -q tests/test_daily_article.py::test_unsupported_claim_anywhere_blocks`，确认因预期能力缺失而失败。
- [x] 技能按提纲、撰写、独立审稿三步输出受限 JSON。数字和方向绑定事实，标题一主两备。用独立上下文检查因果与反例，程序再验全字段。只修复问题段，最多两次。生成读者稿时明确检查许可，沿用原稿未核权声明，不做字符串剥离。
- [x] 执行 `python -m pytest -q tests/test_daily_article.py`，要求全部通过。核查短稿、同义复读、无相反案例、段落引用已失效、隐藏 URL、中文手写数字及用户否定观点，保留受阻原因。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-08 生成可逐句核验的作者稿"`。

### Task 09 · R29-09　栏目封面和数据图

**文件**　新增 `Q/daily_images.py`，复用 `Q/figures.py`，新增 `evaluations/r29/visual-cases.json`。测试 `tests/test_daily_images.py`。

**接口**　`draw_cover(article, theme) -> bytes`，`draw_chart(spec, evidence, theme) -> bytes`，输出 PNG 与独立的可核对数据映射。

- [x] 先写 `test_three_questions_three_distinct_charts`。图位重复、换分母、序列跨批、标签溢出或拿无关图补数均失败。确认内图宽度 1600，封面裁切后主标题完整。
- [x] 执行 `python -m pytest -q tests/test_daily_images.py::test_three_questions_three_distinct_charts`，确认因预期能力缺失而失败。
- [x] 实现统一字体与间距、短标题换行、日期及来源标注。趋势分面、发散条形、排名对比优先。封面只取核验文本与数据纹理。没有足够独立证据时回到选题，不能复制同一幅图。
- [x] 执行 `python -m pytest -q tests/test_daily_images.py`，要求全部通过。检查长中文、极端正负值、零值、缺失、并列和字体不可用。保存合成实图并人工看横版、方形和 320/375/430 像素阅读效果。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-09 制作有数据依据的封面和三类插图"`。

### Task 10 · R29-10　同稿多格式输出与隐私隔离

**文件**　新增 `Q/daily_render.py`，复用 `Q/publication.py`、`Q/studio_store.py`，新增 `evaluations/r29/reader-schema.json`。测试 `tests/test_daily_render.py`。

**接口**　`render(article, evidence, assets, policy) -> Bundle`。仅按读者字段白名单生成 HTML、Markdown、正文结构、图片和 ZIP。

- [x] 先写 `test_public_bundle_excludes_private_material`。在调试信息、图片元数据、图注、文件名植入哨兵，解包逐文件检查泄露、脚本、外链、错位图片、路径穿越及残留占位符。
- [x] 执行 `python -m pytest -q tests/test_daily_render.py::test_public_bundle_excludes_private_material`，确认因预期能力缺失而失败。
- [x] 模板渲染正文及图注，HTML 内嵌图片，微信正文先保留内部图位直到渠道返回受信地址。仅输出已授权内容。私有审校单独存放，禁止直接复用完整创作包作为读者包。必要署名与限制由许可决定。
- [x] 执行 `python -m pytest -q tests/test_daily_render.py`，要求全部通过。比对各格式的标题、关键事实、图序及图注，验证读者包断网可读，复跑 `python -m pytest -q tests/test_studio.py`。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-10 统一出图和读者包并隔离审校记录"`。

### Task 11 · R29-11　把完整成稿带进 DSH

**文件**　新增 `Q/daily_mcp.py`、`P/ui/article.ts`、`P/ui/article.test.mjs`，改动 `Q/mcp_server.py`、`Q/cli.py`、`P/cordis.patch.yml`、`tools/build_dsh_plugin.py`。测试 `tests/test_daily_mcp.py`。

**接口**　独立 `quantpact mcp --daily` 提供 `daily_open`、`daily_status`、`daily_evidence`、`daily_submit`、`daily_view`、`daily_edit`、`daily_cancel`。每次只做权限允许的一步，返回 JobView 及所需字段。

- [x] 先写 `test_one_request_full_article_without_shell`。从“今天的稿子”出发，真实 stdio 连接取得完整图文，断言无路径读取、授权命令、自动发布、用户代签、通用文件和后台委派工具。
- [x] 执行 `python -m pytest -q tests/test_daily_mcp.py::test_one_request_full_article_without_shell`，确认因预期能力缺失而失败。
- [x] 把 02 选定的宿主接口写入构建脚本，独立模式仅暴露日稿动作。将长任务拆成短工具回执与状态更新。按需分段渲染，图像流由宿主本机视图解析，模型不可见私有文件。进度和终态均可重开。
- [ ] 执行 `python -m pytest -q tests/test_daily_mcp.py`，要求全部通过。执行 `node --test plugins/deepseek-harness/quantpact/ui/article.test.mjs`。在实际 DSH 新会话停用 8788 后完成一句话出稿，检查图片真实可见且没有“请继续”。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-11 打通 DSH 一句话图文生成和预览"`。

### Task 12 · R29-12　局部修改、换题、恢复与反馈

**文件**　新增 `Q/daily_versions.py`，改动 `Q/daily_mcp.py`、`P/ui/article.ts`。测试 `tests/test_daily_versions.py`。

**接口**　`revise(job_id, base_revision, patch) -> JobView`，操作仅限段落、选题、图位、题名、风格及恢复。`feedback(job_id, revision, rating, reason)` 只写获准本机元数据。

- [x] 先写 `test_edit_invalidates_only_dependencies`。修改开头不消耗研究次数，换图重查图注，换题生成分支稿，旧版本可恢复，过期写入返回冲突。旧版确认对新版无效。
- [x] 执行 `python -m pytest -q tests/test_daily_versions.py::test_edit_invalidates_only_dependencies`，确认因预期能力缺失而失败。
- [ ] 按稳定块 ID 比较内容与依赖，只重新核查受影响证据和全稿一致性。保留前一版，恢复生成新版本。收集采用、小改、重写、弃用及用时，按周显示高频问题。
- [ ] 执行 `python -m pytest -q tests/test_daily_versions.py`，要求全部通过。对同批稿执行“开头减半、保留图”“换第二个题”“恢复上版”。比较未修改块哈希，测至少 10 次局部改稿 P90。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-12 支持局部改稿、版本恢复和用户反馈"`。

### Task 13 · R29-13　行情就绪触发、休市与恢复

**文件**　新增 `Q/daily_events.py`，复用 `Q/market_store.py`、`Q/schedule.py`，改动 `P/ui/article.ts`。测试 `tests/test_daily_events.py`。

**接口**　`classify_event(status, calendar, policy, now) -> IssueKey | str`。满足条件投递唯一待办，用 02 实测可用的宿主事件机制唤起 daily 会话。

- [x] 先写 `test_coalesces_wake_manual_and_publication`。模拟 16:30 未就绪、17:30 发布、重复通知、睡眠恢复和手动请求，断言只有一篇。19:30 仍无数据只发一次提示。
- [x] 执行 `python -m pytest -q tests/test_daily_events.py::test_coalesces_wake_manual_and_publication`，确认因预期能力缺失而失败。
- [x] 使用本机只读批次状态，避免增设采集任务。交易日、已确认休市、日历未知分别处理。日常配方按既定许可运行。宿主不支持后台推理时明确显示“待打开会话”，下次启动恢复，不私接另一个云端。
- [ ] 执行 `python -m pytest -q tests/test_daily_events.py`，要求全部通过。模拟周末、长假、周一开盘前、断网和修订，检查期号与截止日。真实 DSH 定时到稿且零手工启动才记 L2 通过。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-13 按数据就绪触发并恢复日稿"`。

### Task 14 · R29-14　真人确认与账号绑定

**文件**　新增 `Q/daily_approval.py`、`P/ui/approve.ts`，改动 `P/ui/article.ts`。测试 `tests/test_daily_approval.py`。

**接口**　`confirm(view_event, account_alias, job_id, revision, content_hash) -> Approval`。仅可信用户控件可触发，凭据和内部确认对象不进入模型消息。

- [x] 先写 `test_model_text_cannot_approve`。文本“同意”、伪造工具参数、旧确认重放、换账号、修订、撤权、确认后改图全部拒绝。二次点击只产生同一个外发任务。
- [x] 执行 `python -m pytest -q tests/test_daily_approval.py::test_model_text_cannot_approve`，确认因预期能力缺失而失败。
- [ ] 在最终预览同时展示账号、封面、摘要、图片、日期、差异和审校声明。只有确认当前版本的实际交互才能进入 syncing，绑定批次与精确内容。与原有作者确认要求逐项对照，不预勾选或自动代签。
- [ ] 执行 `python -m pytest -q tests/test_daily_approval.py`，要求全部通过。模拟恶意标题、模型诱导和换批竞争。真实桌面检查消息无法生成有效确认。缺可信动作时本项阻断，禁止改用聊天口令。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-14 将草稿写入限制为明确的作者确认"`。

### Task 15 · R29-15　将同版图文送入微信草稿箱

**文件**　新增 `Q/wechat_drafts.py`、`tests/fixtures/r29/wechat.json`，改动 `Q/daily_jobs.py`、`P/ui/approve.ts`。测试 `tests/test_wechat_drafts.py`。

**接口**　`sync_draft(approval, bundle, client) -> Receipt`，结果仅为 saved_draft、blocked 或 sync_unknown，回执包含本机账号别名、版本及远端标识。

- [x] 先写 `test_timeout_after_accept_never_duplicates`。模拟上传第二幅图失败、微信建稿成功但响应丢失、再次点击和跨进程恢复。对同一确认，服务端只收到一次不确定的建稿请求。
- [x] 执行 `python -m pytest -q tests/test_wechat_drafts.py::test_timeout_after_accept_never_duplicates`，确认因预期能力缺失而失败。
- [ ] 以经核实的官方约束做预检。独立连接器最小化权限，按素材散列复用封面与正文图，校验返回域名和数量后组装安全正文。写前复核账号、授权和哈希。只允许素材、草稿及必要核对操作。同步前持久化意图，结果不明先查回执，不能查明则交作者核对。
- [ ] 执行 `python -m pytest -q tests/test_wechat_drafts.py`，要求全部通过。模拟凭据过期、限额、标题过长、图片拒收、服务端过滤样式。最终在获准账号另行验证两份草稿的标题、封面、正文、内图和手机预览，禁止自动发布、覆盖或删除。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-15 写入可追溯且不重复的公众号草稿"`。


### Task 16 · R29-16　双副本回归与成稿盲评

**文件**　新增 `evaluations/r29/{cases.json,run.py,score.py,regress.sh,review.md}`，改动 `docs/phase-acceptance-r29.md`。测试 `tests/test_r29_acceptance.py`。

**接口**　`run.py --suite normal|faults` 输出脱敏结果，`score.py` 检查样本数、失败、P90 和人工量表。

- [x] 先写 `test_failed_and_skipped_stay_in_denominator`。20 例内 3 次失败判不通过。关键事实错误一项即使总分满分也失败。模拟账号、脚本回执和真实渠道验收须分栏。
- [x] 执行 `python -m pytest -q tests/test_r29_acceptance.py::test_failed_and_skipped_stay_in_denominator`，确认因预期能力缺失而失败。
- [ ] 先冻结样本、预期值和计分。参考 R28 评测脚本另写两副本回归，不复制旧分支硬编码。核对金融计算、原工具目录、工作台和导出，新增图文测延迟和盲评。失败加回归后重跑整组，保留首轮。
- [ ] 执行 `python -m pytest -q tests/test_r29_acceptance.py`，要求全部通过。执行 `sh evaluations/r29/regress.sh`。输出两边提交与环境、通过/跳过/失败数、原有金融值逐项差异、30 例明细、10 篇盲评和 3 档视口证据。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-16 冻结对照、故障矩阵和成稿质量评估"`。

### Task 17 · R29-17　稳定安装、试运行和回退

**文件**　新增 `docs/daily-r29.md`、`docs/delivery-r29.md`、`tools/package_r29.py`，改动 `README.md`、`docs/phase-acceptance-r29.md`。测试 `tests/test_r29_delivery.py`。

**接口**　`package_r29.py --output var/release` 生成版本化源码、插件模板、依赖锁及校验清单。不携带机器路径、启用状态、令牌或正式数据。

- [x] 先写 `test_reinstall_and_rollback_preserve_versions`。用干净环境安装候选，生成样刊、升级、回退。旧稿可查，新稿不丢失，旧授权不自动恢复，不产生第二个调度任务。
- [x] 执行 `python -m pytest -q tests/test_r29_delivery.py::test_reinstall_and_rollback_preserve_versions`，确认因预期能力缺失而失败。
- [x] 记录安装、暂停、撤权、备份、恢复、草稿重复核对和卸载步骤。保留 R28 安装。稳定目录试用与研发测试分开，只带回匿名通过结论。发布文档按已证实的 L1/L2/L3 标示能力。
- [ ] 执行 `python -m pytest -q tests/test_r29_delivery.py`，要求全部通过。执行 `python tools/package_r29.py --output var/release` 并校验清单。在获准环境按规格完成 5 个交易日、2 个休市场景和渠道核对，作者独立填写结论。
- [x] 核对本项暂存文件后执行 `git commit -m "R29-17 补齐部署回退和作者试用记录"`。


**首轮试验后的补测**　对第 11 项的结构化返修和独立审校补回归，再按第 16 项的原始样本和评分标准重测。保留首轮。程序通过的稿件仍需作者独立评价。

## 评测样本、验收单和交接

**20 个正向场景**　放量与上涨面 4 例，成交剔除 3 例，MA20 有效分母 3 例，板块排序 3 例，过半持续性 3 例，周复盘 2 例，指标解释 2 例。每类有一个容易错读的对照。固定题型以外额外执行自动选题模式，不能预先把答案放进提示词。20 例使用同一指定模型与隔离会话，数据为合成，记录模型、版本、机器、耗时、工具次数、用量、修改次数和结果。未经许可不发送模型请求。脚本替身仅算协议测试。

**10 个异常场景**　未到数、日期缺失、运行换批、合格分母为零、复跑不符、撤销权限、工具超时、休眠后重复投递、正文夹带私人信息、草稿回执丢失。逐项写预期状态与禁止副作用。另在单测覆盖旧版兼容和多会话竞争。

**完整回归**　在各自隔离目录设置好环境后，`regress.sh` 依次执行下列命令，分别保存输出。用与实际基线匹配的比较脚本核对同一批 5,000 只 × 24 期合成行情。只在候选运行 R29 新测试。真实 DSH、Docker、微信未运行时必须注明，不以跳过视为通过。

```sh
uv lock --check
uv pip check
python -m pytest -q
node --test tests/*.test.mjs
git diff --check
```

**作者验收单**　每次记录一行，不要求提供私人截图。试用结论与合入确认各自独立。

| 发稿日 / 截止日 | 题型与版本 | 自动准备 | 图文完整 | 改动与分钟 | 评分 | 草稿核对 | 问题与结论 |
|---|---|---|---|---|---|---|---|
| 由作者填写 | | | | | | | |

- [ ] L1　一句话获得完整正文、封面、至少三张有效内图及预览，在会话内完成一次改稿和一次恢复。
- [ ] L2　数据就绪自动生成，重复通知不重复计费，未更新或休市正确处理。实测无需人工发起。
- [ ] L3　一次真人确认后，授权账号的草稿箱实际可见同版图文，手机预览无缺图和错位，无公开发表。
- [ ] 数据、质量、时间、操作数及试用按产品规格逐项记录。真实渠道未验证时不得写“可以直接入稿”。
- [ ] 作者结论与是否同意合入分别填写。失败项附复现、影响、修复版本及复验结果。

**合入前后**　停止本轮任务与测试服务，确认无遗留容器。把代码、模板、计划、规格、脱敏验收记录提交至 R29 开发仓库，检查分支、暂存、未提交内容及全部需保留材料。仅在用户验收及合入决定后，由创建本轮的正式分支获取该开发提交并 `git merge --ff-only`。检查 post-merge 清理输出。若目录仍在，先检查未提交文件、其他分支、暂存及非临时文件，处理后从正式仓库运行 `python3 tools/dev_copies.py clean`。不按轮次前缀删除，不将正式安装或备份放入轮次目录。
