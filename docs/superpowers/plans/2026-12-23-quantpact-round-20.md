# 第二十轮 · QuantPact 提问按需计算与本机运行保障实施计划

> **执行说明**　2026-12-23 已确认实施，三线已完成[联合技术验收](../../phase-acceptance-r20.md)，2026-12-24 用户确认验收通过。延续独立本地副本和 `superpowers:executing-plans` 的执行方式，按复选框逐项推进。两个 P2 拆成三条实施主线，完成后统一评审一次。本文数字除明确标为实测的部分外，均为拟定标准。

**目标**　加快板块快捷提问，及时拒绝无效预设，让用户看清更新延迟、写稿冲突、版本增长，以及最近的工作是否已得到备份和恢复验证。

**架构**　问答先核验批次与修订证据，再按问题选择计算范围。调度、编辑和备份沿用现有入口，只在本机保留有上限的统计和独立回执。版本规模先测后定，保留可从原记录重建的能力。

**技术栈**　Python ≥ 3.11、FastAPI、HTTPX、Decimal、fcntl、JSON、Jinja2、原生 JavaScript、pytest、Node 和现有浏览器测试环境。配对测量固定 Python 3.13.12、R19 依赖锁与同一台机器。

**依据**　[上次评审第 ④、⑤ 项](../../architecture-r18.md#next) · [R19 联合验收](../../phase-acceptance-r19.md) · [正式基线](../../baseline-r19.md) · [观察安排](../../roadmap.md)

## 一、建议批准的范围

| 原问题 | 本轮交付 | 用户判断是否有效的依据 |
|---|---|---|
| P2 ④ 交互性能 → A | 无效预设提前返回，`boards` 只算所选日交易板块 | 同样的问题和批次，答案、证据与错误不变，P95 至少下降 30% |
| P2 ⑤ 运行保障 → B | 两路调度、提问频次、编辑与导出、历史待核的本机汇总 | 能区分任务启动迟、前一路阻塞、服务端锁忙、浏览器仍在重试和实际写入失败 |
| P2 ⑤ 运行保障 → C | 20、100、500 版本测量，快照覆盖与隔离恢复凭据 | 版本变多是否拖慢保存有数据可查。能看出上次备份后有没有新稿、哪一份快照真正恢复过 |

**本轮取舍**　A 只优化明确预设。B 保留先市场后自选的顺序，先量出影响。C 的版本性能测试、容量报告与恢复证明必做，持久索引、分页或清理没有预先获准。无近期证据支持扩大改造时保留原实现。第 ⑥ 项数契批量和进程生命周期仍按条件触发，六产品、DPR 和 R17 查询机制不动。作者盲评、真人找稿耗时另记，不以自动测试代替。

### 日常使用时应看到什么

以下为拟定界面文案示例，数字是演示值。原诊断页默认保留简明状态，展开后才看统计细节。

- “自选在计划时间后 128 秒开始。后台启动晚 8 秒，等待全市场 120 秒，自选执行 3 秒。”
- “草稿已保存。首次尝试遇到写锁，重试 2 次后确认。周期版本未能创建。”
- “今天 16:00 创建的快照已校验。16:40 核对发现工作目录有变化，最新内容尚未确认有备份。该快照未做隔离启动验证。”

建议新增汇总在 R20 获准正式启用后默认开启，日常只保留本机统计。复用本机配置目录，在 `~/.config/quantpact/observations.off` 存在时停用新增统计。开关只控制新增计量，停用后仍能核对备份。页面明确显示状态和停用方法，无需调整行情更新开关。技术验收须分别覆盖开、关两种状态。

### 基线与隔离

- 两仓标签 `baseline/2026-12-23-r19`，QuantPact `1885f40`、DatumPact `a0b4696`。R19 已优化 MA20 的同请求计算，未改问答入口。R18 的耗时只能用于定位，正式对照全部重测 R19。
- 用独立本地对照副本与候选副本，不关联 Git 工作树。临时 HOME、独立虚拟环境、回环随机端口、模拟提供方和合成批次。实施与验收均不连接正式 8788、不动登录任务、开关、凭据、工作稿、真实备份及原始观测数据。
- 保留 100 只自选、45 个自然日窗口、至少 20 个观测日、默认请求间隔 1.25 秒和原重试上限。北京时间 16:30、17:30、19:30 时段与 900 秒检查不变。回查默认关闭，每自然日额外最多 4 次。
- 不改变 600 ms 防抖、写前锁忙 150/350/700 ms 重试、300 秒周期留点、审校三项确认、原稿与导出依据的保留规则。不增加外传、后台常驻服务、数据库或依赖。
- 本轮技术验收只用隔离样本。正式切换需后续确认，届时另行固化、备份和恢复。独立加密介质实测继续暂缓。

### R19 本轮预查实测

2026-12-23 在 R19 用临时 HOME、进程内 HTTP 和 `tools/benchmark_research.py::build_batch` 的 24 期 × 5,000 只合成数据复测。全程未访问正式服务。下表耗时单位为毫秒。

| 提问，`issue15`，最新日 | HTTP | 完整分析次数（含 2 次预热） | 20 次 P50 | P95 |
|---|---:|---:|---:|---:|
| `boards` 板块等权排名 | 200 | 22/22 | 432.80 | 503.27 |
| `topics` 选题 | 200 | 22/22 | 438.52 | 499.71 |
| `unsupported_r20` 无效预设 | 422 | 22/22 | 461.69 | 514.30 |
| `board` 均值与上涨面比较 | 200 | 22/22 | 434.51 | 515.16 |

提问样本带调用计数探针，P95 取第 19 项。按 503.27 ms 举例，下降 30% 对应约 352 ms，正式门槛按当次同机 R19 配对值计算。注意 `board` 与 `boards` 的事实依赖和回复结构不同。

| 同日同题手动检查点数 | 保存 P50 | 全量列表 P50 | 首个版本对比 P50 |
|---:|---:|---:|---:|
| 20 | 45.48 | 45.73 | 43.64 |
| 100 | 50.36 | 51.67 | 44.64 |
| 500 | 71.28 | 75.76 | 45.00 |

每格预热 2 次、正式 10 次。单目录、同批次、最近已留点，保存均返回 `protection=unchanged`。500 版相对 20 版，保存中位时间增加 25.80 ms，列举增加 30.03 ms。对比只读取历史版本，未执行恢复写入。这里没有测量周期到期、跨目录、冷启动、恢复和真实使用频率，不能据此决定新增索引。附录给出预查脚本。

### 统一评审最应防止的五类错误

1. 过期页面又携带错误预设时，原本应提示批次变化却变成问题错误。A1 用组合错误锁定优先级。
2. 历史日板块查询混入最新日，或把 `board` 的事实说明误当作 `boards` 的名单统计。A2 做同批跨日、跨批同日和相似键回放。
3. 两页同时保存、导出回执丢失、旧自选任务迟到，把重试次数当作失败人数或重复成功。B2 分开统计请求、写入和界面确认。
4. 最近刚验证过旧快照，随后新增稿件或归档，界面仍暗示已全部覆盖。C2 要求绑定清单、快照和核对时点。
5. 大量版本下漏掉较旧检查点、错取异批记录，或为提速跳过来源校验。C1 逐项比对原始记录并验证索引失效时的行为。

## 二、实施顺序与文件责任

下文应用文件相对 `src/quantpact/`，其余相对仓库根目录。每项在隔离副本先做失败测试，再做最小修改并复验。同组任务完成时提交本地变更，最终只出一份验收报告。

| 任务 | 核心位置 | 交付与依赖 |
|---|---|---|
| QP-115 | 新增 `tools/benchmark_r20.py`、`tools/r20_gate.py`、`tests/test_r20_gate.py` | 固定版本、题集、异常和判定器，先封存 R19 原始结果 |
| QP-116 · A1 | `research.py`、`research_context.py`、新增 `research_questions.py` | 公用问题分流和同请求校验，基于 115 的错误对照 |
| QP-117 · A2 | `market.py`、新增 `market_boards.py`、`research_questions.py`、`research.py` | 复用交易板块算法与原回复，依赖 116 |
| QP-118 · B1 | 新增 `observations.py`、`update_result.py`、`market_refresh.py`、`watchlist.py`、`update_health.py` | 有界汇总、调度与自选事件，供 B2、C2 使用 |
| QP-119 · B2 | `research.py`、`static/research.js`、`static/review.mjs`、`static/health.mjs`、`templates/research.html` | 交互与落盘分开计量，原诊断页可查，依赖 118 |
| QP-120 · C1 | 新增 `tools/benchmark_versions.py`、`tests/test_version_scale.py`，视结果调整 `checkpoints.py` | 版本增长与占用测量，可独立于 B 运行 |
| QP-121 · C2 | `tools/local_snapshot.py`、`tools/recovery_probe.py`、新增 `tools/check_local_recovery.py`、`update_health.py`、`static/health.mjs` | 快照、覆盖、恢复分开核实。复用 B 的诊断展示，覆盖计算独立于统计 |
| QP-122 | `tools/r20_gate.py`、`docs/phase-acceptance-r20.md`、`docs/research.md`、`docs/STATUS.md`、`docs/roadmap.md` | 三线合并后复验、回退和一次联合评审 |

### QP-115 · 先固定对照

- [x] 写 `test_reject_mixed_runs`、`test_no_missing_or_duplicate_samples`、`test_gate_boundaries`。在隔离副本执行 `python -m pytest -q tests/test_r20_gate.py`，先确认缺判定器或混合样本未被拒绝。
- [x] 实现 `verify(folder: Path) -> dict`。每对保存运行编号、基线和候选提交与源码摘要、DPR、依赖锁、Python 路径和版本、机器、样本与工具摘要、顺序、探针状态、每次耗时、响应摘要和异常。源树或输入不符、缺样本、负值、非有限数、无效断言均拒绝。退出码 0 通过，1 未达目标，2 证据无效。
- [x] 用同一份外置测量工具分别加载两个副本，校验被测模块的实际路径。先跑 R19 对 R19，证明答案对照完全相等，错误注入能被检出。相同版本没有加速，不应被判为性能达标。
- [x] 重跑上列测试为绿，记录对照清单，提交 `QP-115 freeze R19 replay cases and validation rules`。所有原始数据留在隔离副本的 `var/r20/`，不提交运行目录。

## 三、A · 提问按需计算

### QP-116 · 优先级和无效输入

- [x] 在新增 `tests/test_question_routes.py` 写 `test_invalid_preset_skips_analysis`，断言合法批次上未知非空字符串为 422、`market.analyze` 和模型各 0 次。用 `python -m pytest -q tests/test_question_routes.py` 先复现 R19 仍调用 1 次。
- [x] 以 `research_questions.route(body: dict) -> str` 分成 `reject / boards / full`。有效预设从现有历史、交叉、深度、选题及基础题集合生成，避免重复维护不同名单。缺省和现有假值预设仍走原自由文本分支，包括 1 至 160 字、日期限制、模型配置变更、禁答范围和无模型降级。非空异常类型按原 HTTP 契约处理，不引入 500。
- [x] 保留 FastAPI 请求解析、`draft_request` 授权和格式归一。在线程池内对一个请求只读取一次已验批次。抽取 `research_context.checked_question(root: Path, body: dict) -> dict`，检查批次摘要、日期、私有文件、修订记录可用性。无效预设在上述检查通过后直接复用原 422 文案。完整路径复用已读数据，保留动态留题与决策，避免二次加载或更改导出复核顺序。
- [x] 新增 `test_precedence_matrix`。以正常、错误预设、错误格式、陈旧摘要、缺日、修订依据损坏、权限异常、无令牌和非对象请求构造单错与组合错。对已解析对象锁定授权 → 格式 → 批次与依据 → 题目次序。框架解析错误按 R19 实际响应对照。检查状态码、错误码、文案与调用数，禁止越权返回事实。
- [x] 重跑上述文件及 `tests/test_research.py tests/test_market_revisions.py tests/test_research_concurrency.py`，全部通过后提交 `QP-116 reject unknown presets after batch checks`。

### QP-117 · 板块统计按需计算

- [x] 新增 `tests/test_question_boards.py::test_boards_exact_reply_without_full_analysis`，对照 R19 原响应并断言完整分析、选题排序、历史分组、成交交叉和模型调用均为 0。先在 R19 跑出调用次数失败。
- [x] 提取共同的分组累计与排序，提供 `market_boards.rank_day(rows: dict) -> list[dict]`。沿用 `market_rules.board` 分类、Decimal 涨跌幅、先按组等权求均值再舍入两位、按舍入后涨跌幅降序和名称升序，沿用前四组、分母与缺失说明。完整分析在原遍历内复用相同累计规则，不为板块再扫描一遍全部历史。
- [x] 快捷入口只用当次已校验批次中的选中日。共用板块回复格式化函数及日期、来源、批次摘要、空事实列表与空主题。保留 `board`、`impact`、`topics`、历史、交叉和所有自由文本的完整路径。禁止跨请求共享可变结果、使用过期留题、将缺失数据当作零。缺合法计算依据时沿用原错误或退回完整校验。
- [x] `test_same_day_republish` 与 `test_history_and_ties` 覆盖同日重发、最早日、最新日、等值排序、舍入临界、单成员、涨跌平、成员变化、冻结留题和修订。20 组交错读取不得混合两个批次。重跑 `python -m pytest -q tests/test_question_boards.py tests/test_question_routes.py tests/test_market_lenses.py tests/test_research_facts.py` 并校验 G1、G2，提交 `QP-117 compute board rankings for the selected day`。

## 四、B · 让更新和写稿问题可定位

### QP-118 · 调度、历史待核与本机统计

现有 `update_result.run_updates` 顺序执行两路，`report` 只留最近 30 份运行记录。按次数保留无法保证覆盖 10 个新观测日。沿用原记录与健康接口，新增独立的按日汇总，不从最近一次状态倒推过去十天。

- [x] 在 `tests/test_observations.py` 写 `test_market_delay_is_not_watch_fetch_time`，注入时钟，模拟启动迟 8 秒、市场占用 120 秒、自选执行 3 秒。断言三项分别为 8、120、3，跳过任务没有取数耗时。先运行 `python -m pytest -q tests/test_observations.py` 确认缺少新统计。
- [x] 提供 `observations.record(kind: str, fields: dict, *, now: datetime) -> bool` 与 `summary(*, now: datetime) -> dict`。只接受固定事件和白名单字段。北京时间分日，时刻用带时区时间，耗时用单调时钟。调度每路记录首末开始时刻、计划时段、目标日、实际日、各结果计数、锁忙、HTTP 重试和错误阶段。周期唤醒没有可靠计划时刻时记未知。市场结束到自选开始的间隙与自选等待前一路的时间分列，跨时段按实际启动规则核对。
- [x] 回查按“本轮可核验的复用日、已核验日、不完整日”分别计数，固定窗口跨轮按日期去重，关闭和无分母记不适用。沿用 R19 的历史待核信号，分别记首次发生、持续、已补回、正常滚出、换名单不可比、编辑使旧任务作废及后续重取。只有同一可比范围内确实补齐才能记补回。没有可靠关联时标未知，不持久化名单或其指纹。
- [x] 汇总存于 `~/.local/state/quantpact/observations/`，不放进工作数据树。新增统计设独立开关，可在本机停用，关闭不影响原健康记录。私有目录 0700、文件 0600，拒绝链接和异常权限。独立短锁串行合并、同目录原子替换，严禁在市场、自选或导出写锁内写统计。超过预算放弃统计并显示可识别的缺口。保留最近 60 个自然日，合计 ≤ 5 MiB，仅轮转本功能生成的汇总。保留按日样本数和固定分桶，近似分位数标清桶界。
- [x] `test_daily_rollover_and_faults` 覆盖 65 天、同日多次、跨午夜、休眠、时钟回拨、双进程并写、磁盘满、权限异常、损坏记录和中途退出。正常双进程各 100 次统计能核账，故障时主任务结果、数据和退出码不变，禁止把缺记录补成成功。重跑 `tests/test_update_result.py tests/test_update_health.py tests/test_watch_history.py tests/test_watch_concurrency.py tests/test_observations.py`，提交 `QP-118 summarize local scheduling and history outcomes`。

### QP-119 · 提问、编辑、导出与诊断展示

- [x] 在新增 `tests/observations.test.mjs` 和 `tests/test_interaction_stats.py` 先写 `test_retry_is_one_save`、`test_lost_export_ack`。两次写前锁忙再成功应得到 3 个请求、2 次锁忙、1 次成功落盘、1 个界面确认。导出已发布但回执丢失应得到 1 次归档、0 次确认、1 次结果待核，不能自动重发。先在旧版验证无此汇总。
- [x] 服务端按固定枚举统计首页、`boards`、其余预设、自由文本、无效问题、保存和导出耗时与结果。分别记录版本冲突、审校过期、导出遇锁、保存遇锁、检查点失败、正式稿已发布。只有锁持有方有明确依据时才能归因于导出，否则显示“写锁忙，来源未知”。保存成功与周期留点失败可同时出现。
- [x] 浏览器从一次编辑的末次输入起，分开记录第一次尝试、最终确认、取消、失败及待核，包含防抖和重试。补充重新预览次数。页面关闭和网络断开可导致缺报，不用请求返回时间推算实际落盘。服务端确认写入依据来自 `drafts.save` 和正式归档发布结果。禁止混用浏览器和服务端时钟，禁止以点击次数推断作者收益。
- [x] 浏览器只提交粗分桶和固定结果枚举，复用现有本机令牌，新增 `POST /api/market/observations`，请求体 ≤ 2 KiB，无令牌拒绝，未知字段、越界、任意文本拒绝。只在交互完成后异步上报，失败不阻塞写稿。客户端数据单列，不作为落盘或备份成功的依据。不得保留提问或答案原文、证券代码、名单、正文、作者身份、模型配置、令牌、文件路径或原始异常。
- [x] 在数据中心现有更新诊断内增加折叠摘要，展示覆盖天数、两路耗时、历史待核、提问结构、保存与导出冲突、版本规模和本机保护状态。自选页只显示自选摘要。无样本显示“未观察到”，有采集缺口显示“记录不完整”，停用显示“未开启”。更新有变更的入口及模块引用参数，覆盖旧标签页与旧服务端返回缺字段的情况。
- [x] 运行 `node --test tests/observations.test.mjs tests/save-state.test.mjs tests/watch-state.test.mjs` 与 `python -m pytest -q tests/test_interaction_stats.py tests/test_update_health.py`。哨兵字符串扫描文件、响应和日志，泄露 0。模拟诊断端点超时、写失败、并发两页，不改变原保存顺序、故障提示与重试次数。提交 `QP-119 distinguish user confirmations from committed writes`。

## 五、C · 版本增长和恢复证据

### QP-120 · 版本规模与优化决策

R19 的 `periodic` 扫描同日同题记录，到期时 `capture` 还会去重。列表接口传入 `limit=None`。按编号读取还会遍历目录，再核验非自动版本的来源。不同操作应分别量化。

- [x] 在 `tests/test_version_scale.py` 写 `test_every_version_reachable`、`test_restore_never_crosses_batch`、`test_scale_decision_needs_repeated_evidence`。先用漏一项、来源损坏和仅一次慢样本验证判定器拒绝错误结论。
- [x] 实现 `tools/benchmark_versions.py`。主矩阵为 20、100、500 个同日同题同格式有效版本，各测 1 个和 100 个日期/选题目录。多目录用独立合成批次构造，匹配目录顺序按实测记录。另测五格式混存、其他批次、相同创建时刻、同正文不同版本。分开记录单一来源与多份独立来源的数量、字节、增量和去重。
- [x] 每格分别测普通保存、满 300 秒需新建留点的保存、手动留点、全量列表、指定早中晚版本对比和同批恢复。预热 5 次，正式至少 50 次，3 轮。准备和回置不计时，每次写操作从相同规模开始，恢复后核对新版本、恢复前留点、旧审校失效和重新导出。另报首次启动耗时、持锁时间、浏览器可见列表时间、数据快照增量及恢复时间。进程重启不等于操作系统冷缓存。
- [x] **触发条件**　同一操作和目录布局至少 2/3 轮出现 500 版 P95 超过普通保存 100 ms、到期保存 200 ms、列表或对比 300 ms、手动留点或恢复 500 ms 中的对应预算，或相对 20 版达到 2 倍且增加 ≥ 50 ms，才做优化实验。首次复制大批次来源单列，先区分来源复制、全量扫描、目录定位和渲染各自占用。
- [x] **采用条件**　优先同请求复用一次已校验扫描或按已知日期和选题直接定位，缺失、损坏和异批的拒绝行为不变。仅当触发项在 500 版 P95 改善 ≥ 25%、回到预算内、20 和 100 版各项 P95 增幅 ≤ 10%、内容与来源核验 100% 一致，才纳入候选。若确需持久索引或分页，先在隔离实验验证删除重建、旧记录和并发新增无漏项，再单列架构决策供复审。禁止自动删稿、合并手动版本、截断旧记录或减弱去重。
- [x] 执行 `python -m pytest -q tests/test_version_scale.py tests/test_checkpoints.py tests/test_export_integrity.py` 和 `node --test tests/checkpoints.test.mjs`。漏版本、串稿、越批恢复、错判存档和证据损坏后仍放行均为 0。提交 `QP-120 measure version growth and record adoption decision`，附保留、采用或待优化结论。超过预算且未解决须在最终报告列为未达标，不能以完成测量代替性能通过。

### QP-121 · 本机快照究竟保护到了哪一步

R19 的 `snapshot.json` 可展示快照时间、文件数及 24 小时新鲜度。`verify` 核对备份自身，`restore` 生成隔离目录。仅凭这些时间和文件数无法知道后来有没有新稿，也无法证明恢复副本能正常打开。

| 展示项 | 允许给出肯定结论的条件 | 失效或降级 |
|---|---|---|
| 快照已校验 | 备份清单与快照目录逐文件校验通过，记录快照编号、清单摘要、验证时点 | 重新验证不重置快照年龄。超过 24 小时单独提醒，损坏标失败 |
| 截至核对时与当前工作一致 | 以相同备份范围重新计算工作目录清单，与已验证快照逐项相同 | 增删、同名同大小替换、仅新增手动版本或归档均标“内容已变化”。无法稳定读取标“待核对” |
| 已隔离恢复并启动 | 同一快照恢复到全新目录，清单相同、来源可读、应用离线启动和页面核验通过 | 只生成目录显示“已复制，未验证启动”。旧快照成功不能替新快照背书。失败保留上次成功时间与最新失败状态 |

- [x] 写 `tests/test_local_recovery_status.py::test_old_receipt_cannot_cover_new_work`，先复现刚备份后改动一份同长度稿件仍会显示快照时间很新。再写 `test_restore_receipt_is_bound_to_manifest`，旧回执、旧编号、新清单混用均不得宣称已恢复。
- [x] 保持 `tools/local_snapshot.py` 现有命令、编号、文件清单和备份范围兼容。新增 `tools/check_local_recovery.py --snapshot <编号> --mode coverage|restore`。只接受现有编号规则。覆盖核对用两次稳定清单、写入状态与原清单交叉核对，活跃写入或前后不一致时拒绝确认。恢复模式用全新私有目录，另复制一份临时工作副本启动 `recovery_probe.probe`，不向备份和正式目录写回。
- [x] 新回执按快照编号与清单摘要绑定，记录核对时间、阶段、结果、数量和耗时。仅存本人可读状态目录。健康查询只读小回执，禁止每次打开首页扫描工作树。通过明确的本机命令做完整核对，页面给出命令与最近核对时点。已知后续写入可将旧结论降为待核，写入提示不得单独证明覆盖。旧版缺字段、时间倒退、异常权限或回执损坏时显示未知。
- [x] 正常、历史待核、采集中断、500 版大目录四组分别完成备份、复核、隔离恢复、只读原副本和临时副本启动。覆盖留题、修订、检查点来源和正式归档。注入坏清单、来源缺失、链接、快照移除、启动超时、磁盘满和中途终止。恢复成功误报、原件变化、越界写入均为 0。回执写失败不能篡改原有备份命令的成功事实，另报回执不可用。
- [x] 执行 `python -m pytest -q tests/test_local_recovery_status.py tests/test_local_snapshot.py tests/test_recovery_drill.py tests/test_update_health.py`，覆盖恰好 24 小时、再多 1 秒及重新验证旧快照。提交 `QP-121 bind local coverage and restore proof to the snapshot`。本机同盘副本不覆盖整盘损坏，未保存输入、凭据和另存下载文件仍在备份范围之外。

## 六、统一评审与验收门槛

### 对照方法

1. A 的服务端端到端测量用原始 R19 与最终 R20，开启拟发布的汇总功能。固定 24 期 × 5,000 只，普通、冻结三题、含修订三种负载分开。每种负载做三对同机相邻运行，顺序 R19/R20、R20/R19、R19/R20。每个版本每题预热 5 次、正式 50 次。题目固定为 `boards`、未知预设、`board`、`topics`。性能测量不开调用探针，不接入外部模型。另跑计数和错误路径。
2. 以单调时钟记录请求发起至完整响应。P50 取中位数，P95 取排序第 `ceil(0.95 × n)` 项。每对改善率为 `1 − R20 P95 / R19 P95`，同负载三对取中位数，三种负载分别判定。原始慢样本与失败均保留。禁止跨负载平均、事后挑选顺序、只重跑更慢一侧。提交修正后重跑受影响的完整配对。
3. B、C 分开注入故障，单独计量诊断开销。R19 相邻写作路径沿用 `tools/replay_r17.py` 的三组、每组预热 5 次、保存 100 次、首页/预览/导出各 20 次。导出持锁另测 30 次。版本规模实验独立运行，不混入常规保存样本。所有时长为本机目标，不能推断真实供应商或模型响应。

| 编号 | 必测样本 | 通过条件 |
|---|---|---|
| G1 问答一致性 | 现有 25 个预设 × 5 个所选日 × 3 种负载，至少 375 组。另测五种稿件格式、40 组自由文本和 ≥ 30 组合错误 | 375/375 与 R19 的状态、正文、主题、来源、证据、分母、排序、空值、缺失提示及字段有无一致。需要 band、cut、group 的题提供合法参数并另测非法值，每个可回答题至少有一例有效回答。越权、混批、错误优先级偏差均为 0 |
| G2 提问速度 | 三负载 × 三对 × 四题 | `boards` 与无效预设分别每组 P95 改善中位数 ≥ 30%，任一对不得变慢。无效预设 P95 中位数另须 ≤ 100 ms。两条路径均为 0 次完整分析和 0 次模型调用。`board` 与 `topics` 每组 P50 增幅中位数 ≤ 5%、P95 ≤ 10%，有效完整请求只分析一次 |
| G3 运行汇总 | 10 个模拟新观测日，含 3 个自动时段、重复唤醒、手动、跳过、等待、失败、中断、排队、任务作废与补回。另测 65 天滚动 | 正常样本与注入台账逐项一致，定时误差用注入时钟精确比对。无事件、未采集、记录损坏可区分。调度和提供方调用次数不增加，诊断故障不改变任务状态 |
| G4 隐私与开销 | 100 次健康请求，汇总开关各测一次。双进程并写、恶意字段、超限、链接、磁盘满 | 诊断 P95 ≤ 100 ms。开启后常规保存 P95 相比同版关闭增幅 ≤ 5 ms。汇总 ≤ 5 MiB。敏感哨兵泄露、额外数据外呼、统计造成的主业务失败均为 0 |
| G5 版本与恢复 | C1 全部规模、目录与操作，C2 四组本机恢复与故障矩阵 | 完整提交各组 P50/P95、锁时长、空间与采用结论。原始版本可达率 100%，有效恢复 4/4、恢复误报 0、原目录变化 0。性能按 C1 单独给出结论 |
| G6 R19 三条主线 | 32 日缺口与补回，100 次采集中编辑，迟到成功和失败各 50 次，50 次保存优先、50 次换依据、20 次导出优先 | 缺日保留 32 日。有效并发编辑及保存全部在放行前落盘，P95 ≤ 300 ms。旧任务覆盖、静默缺日、错稿归档、未确认输入被清空均为 0。导出持锁各组 P95 ≤ 200 ms 且相对 R19 增幅 ≤ 10% |
| G7 日常写稿 | 普通、冻结、修订三组，五格式原 80 组，320/768/1440 像素，四题共 40 次保存 | 常规保存各组 P50 ≤ 65 ms、P95 ≤ 100 ms 且 P95 相对 R19 增幅 ≤ 10%。首页、预览、导出各组 P50 增幅 ≤ 5%、P95 ≤ 10%，普通和冻结首页 P95 ≤ 750 ms。80/80 一致。含防抖保存确认 P95 ≤ 800 ms。原自选 18 场景、写作 12 场景、双页、重试与回执丢失均通过 |
| G8 全量兼容 | R19 原 Python 715 项、Node 21 项及新增全部测试，R16 回查、R17 双路 7×7、R18 产品与协议、R19 问题回放 | 按测试标识对照无缺项，失败和跳过均为 0。应用导入图 `groups` 和 `mutual_pairs` 为空。依赖锁、六产品、DPR、模型配置和正式数据不变 |

### 如何判定版本性能

G5 同时给出安全性和性能结论。安全性必须全过。每个操作与目录布局以三轮 P95 中位数对照 C1 预算，超过预算即列为未达标。若只有相对增长触发实验、绝对耗时仍在预算内，实验收益不足时可验收“保留 R19 实现”，须同时列出实验结果和理由。禁止把未启用的候选改进计入正式收益。

### QP-122 · 统一评审、阻断和回退

- [x] 增补 `tests/test_r20_gate.py` 的 `test_missing_gate_never_passes` 和 `test_failed_report_cannot_be_relabelled`。先注入缺失组、伪重复、错配基线、超线、误报恢复和漏掉旧测试，逐项验证退出码。随后接入 G1–G8 全部判据、浏览器记录与恢复清单。
- [x] 隔离副本运行下列检查。正式对照命令为本轮拟实现的接口，实施时将两边路径、所用解释器、原始结果和复核命令记录到报告。

```sh
python -m pytest -q tests
node --test tests/*.test.mjs
python tools/check_imports.py
python tools/benchmark_r20.py pairs --baseline "$R19_COPY" --candidate "$R20_COPY" --output var/r20/final/ask
python tools/benchmark_versions.py --output var/r20/final/versions
python tools/r20_gate.py verify --runs var/r20/final
```

- [x] 合并三线后集中评审问题分流、同批一致性、锁顺序、统计遗漏与降级、文件权限、恢复证据及版本增长。用 R19 在独立副本读取 R20 生成的合成业务数据和快照，核对原稿、版本、来源、名单、历史警告与归档。新状态只存在独立目录，旧版忽略。不能无损读取则阻断切换。
- [x] 提交 `QP-122 record joint R20 verification and field follow-up`。给出逐项目标、实测、判定、样本路径、失败与修正、遗留限制。任一强制项未达或缺证据均不得宣布整轮通过。A 不达标则撤回板块快速分支并保留有效的输入防护，列为部分完成。B 故障可停用新增记录。C 优化不达标撤回实验路径，保留原记录和测量。不得通过放松既定门槛自动验收。
- [x] 正式切换前仍使用 R19。若未来上线后需要回退，先停写、为最新数据另做备份并隔离验证，保全新增稿件和证据，再核对配套 R19 标签，前台和调度一并回切。禁止原位覆盖工作稿。

## 七、正式启用后再观察 10 个新观测日

以正式启用时已有的全市场最新日为起点。只计后续实际新增并成功发布的不同观测日，同日重发、重复轮询和模拟日期不增加天数。期间失败日、等待日、仅自选更新日仍计入运行事件。实现时用模拟时钟验证十日归并与缺口提示，真实观察从正式启用后开始，不阻塞隔离技术验收。若保留窗口内不足十日或采集中断，报告实际覆盖和缺口。

| 观察结果 | 下一步决策建议 |
|---|---|
| 板块快捷提问占比、自由文本与复杂题比例 | 至少 30 次真实提问后再评估扩展。某类其余快捷题占比 ≥ 20% 且 P95 ≥ 300 ms 时，先列出事实依赖再决定是否拆分 |
| 两路排队、实际日落后、回查覆盖 | 自选确实到期且被市场推迟超过 60 秒，涉及 ≥ 2 个不同观测日，再评估调度解耦与配额。休眠迟启、暂停和上游等待单列 |
| 历史待核与编辑后重取 | 分报发生、补回、滚出、名单改变与仍待核。自动重取需要单独核算请求成本，不因观测结果直接打开 |
| 首次保存与最终确认、导出冲突 | 有效样本 ≥ 40 次且含防抖 P95 > 800 ms，或出现归档结果无法核对，按写锁、浏览器和回执分别复盘。错稿或丢稿单例立即处理 |
| 检查点数量、占用、快照年龄与恢复记录 | 实际规模接近压测拐点再考虑结构调整。新稿未覆盖、快照超 24 小时、未做隔离恢复分别显示，不自动备份或删除文件 |

这十日只形成观察结论。没有相应事件时标“未观察到”，样本少时给出数量，不推断故障率为零。是否扩大问答范围、改变调度或引入持久索引另行评审。

## 附录 · R19 预查复现

以下两段分别保存为临时目录内的 Python 脚本，在 R19 项目根目录以独立临时 HOME、`QUANTPACT_OFFLINE=1`、清空 `TUSHARE_TOKEN` 与 `QUANTPACT_LLM_CONFIG` 的环境运行 `.venv/bin/python -IBu`。仅用于复现本计划开头的小样本，正式门槛使用 QP-115 的无探针对照。

### 提问

```python
from pathlib import Path
import re, runpy, tempfile, statistics, time
from unittest.mock import patch
from fastapi.testclient import TestClient
from quantpact import market, quotes, model_settings
with tempfile.TemporaryDirectory() as folder:
 root=Path(folder)
 model_settings.SETTINGS=root/'settings.json'
 b=runpy.run_path("tools/benchmark_research.py")["build_batch"](root)
 print(len(b['days']),len(b['days'][max(b['days'])]))
 app=quotes.create_app(None,watch_root=root/'watch',market_root=root)
 with TestClient(app,base_url="http://127.0.0.1") as web:
  web.headers["X-QuantPact"]=re.search('name="market-token" content="([^"]+)"',web.get("/").text)[1]
  body=dict(digest=b["digest"],day=max(b["days"]),format="issue15")
  for key,expected in [('boards',200),('topics',200),('unsupported_r20',422),('board',200)]:
   times=[]
   with patch.object(market,'analyze',wraps=market.analyze) as m:
    for i in range(22):
     start=time.perf_counter_ns()
     resp=web.post('/api/market/ask',json=dict(body,preset=key))
     times.append((time.perf_counter_ns()-start)/1e6)
     assert resp.status_code==expected,resp.status_code
    print(key,m.call_count,round(statistics.median(times[2:]),2),round(sorted(times[2:])[18],2))
```

### 版本

```python
from pathlib import Path
import re, runpy, tempfile, statistics, time
from unittest.mock import patch
from fastapi.testclient import TestClient
from quantpact import market, quotes, model_settings
with tempfile.TemporaryDirectory() as folder:
 root=Path(folder)
 model_settings.SETTINGS=root/'settings.json'
 b=runpy.run_path("tools/benchmark_research.py")["build_batch"](root)
 print(len(b['days']),len(b['days'][max(b['days'])]))
 app=quotes.create_app(None,watch_root=root/'watch',market_root=root)
 with TestClient(app,base_url="http://127.0.0.1") as web:
  web.headers["X-QuantPact"]=re.search('name="market-token" content="([^"]+)"',web.get("/").text)[1]
  body=dict(digest=b["digest"],day=max(b["days"]),format="issue15")
  from quantpact import drafts, checkpoints as cp
  from datetime import datetime,timedelta
  body.update(topic='board',version=0)
  start_at=datetime.now(quotes.ZONE)-timedelta(seconds=500)
  ids=[]
  for n in [20,100,500]:
   while len(ids)<n:
    body.update(notes='合成稿'+str(len(ids)))
    record=drafts.save(root,body,drafts.edits(body))
    assert not record['conflict']
    body['version']=record['version']
    ids.append(cp.capture(root,b,record,reason='manual',now=start_at+timedelta(seconds=500-n+len(ids)+1)))
   for op in ['save','checkpoints/list','checkpoints/compare']:
    times=[]
    for i in range(12):
     start=time.perf_counter_ns()
     resp=web.post('/api/market/'+op,json=dict(body,notes='测试'+str(i),checkpoint_id=ids[0]))
     times.append((time.perf_counter_ns()-start)/1e6)
     assert resp.status_code==200,resp.status_code
     if op=='save':
      body['version']=resp.json()['version']
      assert resp.json()['protection']=='unchanged'
     if op=='checkpoints/list':assert len(resp.json()['versions'])==n
    print(n,op,round(statistics.median(times[2:]),2),round(max(times[2:]),2))
```
