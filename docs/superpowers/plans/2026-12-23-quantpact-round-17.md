# 第十七轮 · QuantPact 更新诊断、稿件恢复与模块解耦实施计划

> **执行记录**　用户已确认验收通过。实施使用独立本地副本。切换前必须完成本机真实数据备份与隔离恢复验证，独立介质实测暂缓。本决定取代下文原拟的独立介质放行前置条件。[联合验收报告](../../phase-acceptance-r17.md)记录结果与证据。

**目标**　让作者判断今天哪一路数据可用，找回误改前的稿件，在机器故障后能用独立副本复原工作台。同时降低下一次调整统计或稿件格式时的回归风险。

**架构**　保留单机 Web、独立收盘任务和 JSON 文件。市场与自选独立记录结果，重要稿件增加不可覆盖的检查点，备份在已解锁的独立加密介质上验证。将无副作用的规则从网页、文件读写和调度代码中移出。

**技术栈**　Python 3.11+、FastAPI、Jinja2、原生 JavaScript、Decimal、fcntl、AST、pytest、Node、uv 锁定环境和现有 macOS LaunchAgent。无需新常驻服务、数据库或第三方模型。

**依据**　[原架构评审 §8](../../architecture-r15.md#next) · [R16 验收](../../phase-acceptance-r16.md) · [已切换的 R16 基线](../../baseline-r16.md) · [写作规则](../../research.md)。两仓标签 `baseline/2026-12-23-r16`，QuantPact `ed29992`，DatumPact `a0b4696`。

## 一、建议本轮交付什么

原表按顺序排列，未逐项标 P 级。前三项已作为 P0 交付，本轮将第 4、5、6 项按 P1 处理。第 7 项有独立消费方或长窗口需求的前提，暂不改 DPR。产品路线图里自选和数据中心的 P1 功能，仅纳入与这三项直接相关的部分。

|主线|作者能看到的变化|联合验收的关键结果|
|---|---|---|
|A 缩小故障影响|数据中心并列显示市场与自选的目标日、实际日、最近成功、当前原因和下一步。失败一路不遮住另一路|混合结果零误报，旧数据不冒充今日成功。中断后第一次有效检查能恢复状态。诊断中敏感内容零泄漏|
|B 补足恢复能力|写稿时能标记重要版本，误改后先对比再恢复。知道最近一次可用的独立备份距今多久|已确认检查点逐字可恢复，恢复不抹掉当前稿。独立副本目标最多落后 24 小时，标准样本从副本恢复到可核验页面 ≤15 分钟|
|C 减少跨模块耦合|原有四题、旧稿和审校流程继续可用，新增题型或调整计算时不再需要反向依赖网页入口|包内相对导入双向依赖 10 对降至 0，非平凡强连通分量清零。四题及五种格式的有效样本回放无未解释差异|

**建议预算 14 个工程人日**，按 QP-93 至 QP-101 顺序完成，一次独立评审、一次联合验收。A、B、C 可分别停用或回退。准备外部介质、等待真实故障和十个新观测日另计。真实恢复演练不具备条件时，报告须明确写出缺哪项证据。

### R16 已经解决了什么，还有什么缺口

|证据|本轮决策|
|---|---|
|R16 采集阻塞时保存 100/100，普通保存 P50 / P95 为 46.55 / 51.19 ms，浏览器 P95 651.3 ms|保留轻量保存、600 ms 防抖及发布互斥。普通保存不增加全量分析、外盘 I/O 或逐次全批次复制|
|R16 记录采集任务、恢复中断和逐日回查。切换时 220 个工作文件已校验、隔离恢复，原目录未动|复用现有状态、批次摘要、冻结清单、备份工具。补齐跨路结果、同稿回溯和独立介质恢复|
|R16 无留题及三题冻结首页 P50 为 564.11 / 638.10 ms，较 R15 最多上升 8.72%。当时有并行测试|把首页作为放行条件，单列修订证据读取的开销。先测量，不把 8.72% 直接归因为某项代码|
|本次用临时 HOME 和模拟返回值调用 `cli.main()`。市场返回 failed、自选返回 ok 时退出 0。自选失败文本中的合成标记出现在标准输出|CLI 根据本次两路执行结果判定。新增诊断只输出白名单字段，禁止透传供应商错误原文|
|合成批次中让已发布状态的 latest 与实际批次不符，`market.status` 仍返回旧日期。同一稿连续保存 v1、v2、v3，当前为 v3、历史为 0、工作文件仅 1 个|即使状态未标 running 也核对实际批次。区分工作稿、冲突副本、历史批次和主动保留的版本|
|同口径 AST 计入函数内相对导入。R15 为 54 个模块、最大互依组 20、双向 8 对。R16 为 57、23、10。新增 market 与 market_refresh、market_recheck 两对反向引用|按函数职责切断返回路径。该统计描述维护成本，不代表启动导入失败|
|本次额外离线试验，5,000 只 × 24 期，预热 1 次后各 6 次。无修订首页中位 530.4 ms，改倒数第 3 期一只收盘价后 635.1 ms。单测 latest_event 中位 86.2 ms，两份证据共 8,185,522 字节|R16 原基准未覆盖该分支。增加修订组、证据损坏组和容量统计。小样本仅作定位，正式门槛用 QP-93 同机重测|

## 二、全局约束与评审重点

- 仅 QuantPact。保留 24 期目标、20 期下限、60 个自然日回扫、参考目录至少 4,000、交集至少 90%、既有 Decimal 口径和数据不得回退规则。自选仍为最多 100 只、45 个自然日。
- 沿用北京时间 16:30、17:30、19:30 与 900 秒检查。额外历史回查默认关闭，每个北京时间自然日最多 4 次，单页禁重试。未取得可靠日历时不得宣称休市。两个自动更新开关互不修改。
- 采集锁先于市场发布锁。网络、外盘复制和退避不进市场锁。市场与自选不能互持两路写锁。保留原批次摘要、草稿槽位、版本冲突、留题冻结及三项严格布尔确认。预览和导出仍复算，检查点不能继承审校。
- 技术验收用隔离 HOME、合成行情、独立端口、模拟时钟和离线模型。重新从标签取对照，禁用正式调度。真实副本、密钥、名单、稿件、屏幕截图、备份索引和可识别的设备信息不入仓。实施与生产切换分开。
- 提交按届时授权，每个任务保留差异、失败用例及通过日志。未授权提交时保留工作区改动。失败先修正再重跑，不以调宽门槛、移除旧测试或过滤失败样本放行。

**统一评审重点**

1. 上次失败、本次未到时段以及一路失败另一路成功，退出码和两张卡片都不能混淆。见 QP-95、96。
2. 发布成功后状态写失败，或恢复检查时另一进程仍在采集，不能误报失败、重发请求或改回开关。见 QP-96。
3. 两页同时恢复、换批后恢复、同日改组、保存回执迟到，不能覆盖新文字、带入过期引用或继续使用旧审校。见 QP-97、98。
4. 外盘缺失、同名挂载点落在内盘、复制中断、备份内容被改，不能产生绿色成功记录，也不能覆盖上次可用副本。见 QP-99。
5. 多个旧格式开关同时为真、历史日期回放、修订依据丢失，拆模块后仍要定位原稿并拒绝失效审校。见 QP-94、100、101。

## 三、设计与验收口径

### A　把一次调度和上次可用数据分开

数据中心每路显示两行。第一行写实际数据截止日、目标日和最近成功时间。第二行写最近尝试、结果、失败阶段、重试次数、锁忙次数和下一个可尝试时段。若市场沿用昨日数据而自选已更新，页头写“市场仍截至昨日，自选已到今日”，下方保留各自日期。历史研究页另外标清所选观测日。数据过旧时仍允许查看旧批次，继续遵守原审校约束。

|本次结果|判定|作者动作与进程行为|
|---|---|---|
|`ok`|新数据已核验落盘并达到目标，或已核对同日成功批次|显示实际截止日。同一时段不重复取数|
|`waiting`|已取得合法数据，但实际日落后目标日|保留有效数据，提示“可能休市或数据延迟”。仅在后续原定时段再试|
|`skipped`|开关关闭、时段未到、已尝试、空名单或本次未选择该路|注明原因。保留最近一次真实尝试的结果与成功时间，不把上次失败当作本次失败|
|`busy`|另一进程仍持有有效锁，本次未取得执行权|显示进行中，记录竞争，不覆盖持锁者的状态。持锁超时导致本次不能提交则另记 failed|
|`partial`|核心行情到达，额外回查未完成|显示受影响日期及沿用提示。核心可用，沿用 R16 预览、导出警告。若同时 waiting，主结果为 waiting，另记警告|
|`failed` / `interrupted`|本次硬失败、完整性错误，或确认上次执行中断且尚未恢复|保留最近可用数据，给出安全的下一步。失败不阻断另一路。确认中断后不在同一时段盲重放|

**命令约定**　默认保留人类可读输出和空名单 `empty`。新增 `quotes-update --json`，一次输出一个带 `schema=1`、`run_id`、`market`、`watchlist` 的 JSON 对象。任一所选路本次硬失败或未解决的中断返回 1，其余正常结束返回 0，参数错误沿用 2。等待、锁忙和部分完成不能显示为“全部更新成功”。`--now` 仍只刷新自选。退出码不作为判断数据新鲜度的唯一证据。

**数据约定**　每路使用 `outcome, reason, target_day, actual_day, started_at, finished_at, last_success_at, stage, slot, retry_count, http_retry_count, lock_busy_count, warnings`。日期用 ISO，时间含北京时区偏移，未知用 null。成功时间只在该路目标日确实达成时更新，恢复时不能用重启时间伪造。重试次数指同目标日首次实际尝试之后的执行次数，HTTP 重试和锁竞争单列。目标日和实际日分别按本路规则计算。

市场沿用 `status.json`，自选沿用带摘要的 `watch.json`。把本次结果与上次有效状态分开。新字段缺失时只从已核验数据推导，旧文件无需批量迁移。读诊断不发网络请求，不改 slot、预算或开关。只在持有相应锁且再次确认状态时修复衍生字段，损坏时保留现场。锁忙计数不能为了落盘再争抢业务锁，可在独立的受限诊断文件按运行编号记录，最多保留最近 30 次。此文件放在工作数据目录以外的本机私有状态目录，目录 0700、文件 0600，不参与恢复。诊断写入失败只提示诊断不可用。

### B　区分误改、同机损坏和整机丢失

|故障|建议恢复点目标 RPO|建议恢复时间目标 RTO|不覆盖的情况|
|---|---|---|---|
|误改或误恢复|已确认的手动、归档前、恢复前检查点零版本损失。持续成功保存时，按 5 分钟周期保留一个已存版本|从打开版本列表到验证恢复内容 ≤60 秒|浏览器尚未成功保存的输入，以及本机磁盘丢失|
|工作目录受损|最近一次通过校验的本机快照，建议每个有新增工作的日期结束前留一份，显示实际年龄|标准样本隔离恢复并打开页面 ≤5 分钟|同盘故障|
|整机或系统盘丢失|有新增工作的日期每天至少一份独立副本，正常接入下最新已验证副本距当前 ≤24 小时|已备好运行环境、已挂载解锁介质，标准样本 ≤15 分钟|重新购机、重装运行环境、找回解锁凭据的时间另记|

**检查点**　首次成功落盘的工作稿、持续编辑跨过 300 秒后的首次成功保存、主动“保留此版”、有效归档前及恢复覆盖前触发。周期从最近一次成功检查点开始，只对内容有变化的已存版本执行。空闲不补定时写，连续编辑试验每 30 秒保存一次。周期检查点失败时保留已存稿，单独提示保护失败并在下次保存补试。主动保留、恢复前或归档前保护失败则中止相应动作，不误报未保存，不自动重放写请求。

检查点保存格式、日期、题型、批次、原版本、作者编辑字段、创建时间、原因和摘要。只保留引用标记，不存页面令牌或审校确认。自动点只承诺恢复文字。重要点另绑定经校验的原批次，按完整批次摘要去重，已有归档或修订依据可核验复用。恢复到活跃稿必须校验期望版本并生成更高版本。跨批只允许显式复制作者文字到空白新稿，引用替换为“需重新引用”。更早版本、冲突副本和检查点分栏展示。

**介质与留存**　优先使用本人已有、可核实加密状态且物理独立的本地介质。工具只在显式选择并校验目标后写入，不自动格式化、挂载、解锁或上传。目标不存在时严禁创建同名目录退回内盘。默认手动执行，数据中心只读显示最近成功时间、实际年龄与异常。无新工作时显示最近验证时间及“无新增”，无法确定时显示未知。每日工作结束、重要归档或升级后执行。首轮只统计占用，不自动清理快照、检查点和修订依据。

**演练**　沿用停写流程，使用一致的本机快照复制到独立介质，业务锁外校验。先写目标卷私有暂存目录，逐文件核验后同卷原子改名，再从目标重新读取清单。保存两仓代码包、版本与依赖锁摘要，数据与代码互相绑定。原有 `backup / verify / restore` 命令及 R16 快照继续可用。正式数据不原位覆盖。标准样本含 24 × 5,000 日线、四题、四类留题和冻结结果、冲突、归档、修订前后证据、至少 1,000 个检查点，补齐至 1 GiB 合成有效数据。记录实际文件数、字节数和各阶段耗时。

### C　先隔离纯规则，再收拢稿件入口

1. **模块方向**　网页入口调用研究用例，研究用例调用分析、选题和稿件存储。纯规则不导入 HTTP、文件、调度或模型层。原模块保留必要的单向兼容导出，禁止通过把导入挪进函数、动态字符串导入或排除文件降低统计数字。
2. **格式映射**　请求入口统一为 `format`，取 `base / series12 / lead13 / feature14 / issue15`。无新字段时兼容旧开关。旧稿允许 series、lead、feature 叠加，按 feature > lead > series > base 选槽。issue15 与其余真值互斥。若新旧同时给出，必须一致，冲突或类型错误返回 422。服务端在一个适配层还原旧字段语义，不更改已存文件名、槽位摘要或老稿字节。R17 不新增第六种稿件格式。
3. **审校边界**　显式格式与等价旧请求应得到同一内容。四题的可用性和顺序、留题、分组、缺失与审校摘要仍按请求生成。读取 R16 稿件后必须重新预览，禁止从检查点取回已确认状态。新旧并行期间只允许一套写入器。
4. **性能边界**　不缓存整份可变分析字典。数据中心诊断不得触发第二次全量分析或逐请求扫描全部历史备份。若含修订组超线，先定位当前批次重复读取、修订依据核验和模板耗时，任何优化都必须通过“刚核验后原文件损坏，下次读取立即提示不可用”的测试。

## 四、文件分工和实施顺序

下表中 Python 模块、模板和静态资源相对 `src/quantpact/`，工具、测试和文档相对仓库根目录。新增项为规划文件。各任务单独可测，先冻结 R16 对照，再拆纯函数，之后按 A、B、C 接入，最后统一放行。

|任务|新增|重点修改|人日|
|---|---|---|---:|
|QP-93 复现与基线|tools/check_imports.py、tools/replay_r17.py、tests/test_r17_baseline.py|tools/benchmark_research.py|1|
|QP-94 消除导入环|common.py、market_rules.py、market_store.py、quote_data.py、turnover_rules.py、tests/test_import_boundaries.py|见下方逐模块迁移表|2|
|QP-95 两路结果|update_result.py、tests/test_update_result.py|cli.py、market.py、market_refresh.py、watchlist.py|1.5|
|QP-96 状态核对与展示|update_health.py、tests/test_update_health.py|quotes.py、research.py、templates/research.html、templates/quotes.html、static/research.js、static/watchlist.js|1.5|
|QP-97 检查点存储|checkpoints.py、tests/test_checkpoints.py|drafts.py、research.py、tools/local_snapshot.py、.gitignore|2|
|QP-98 恢复交互|static/checkpoints.mjs、tests/checkpoints.test.mjs、tests/test_checkpoint_editor.py|research.py、templates/research.html、static/research.js、static/review.mjs|1.5|
|QP-99 独立介质恢复|tools/recovery_drill.py、tests/test_recovery_drill.py|tools/local_snapshot.py、tests/test_local_snapshot.py、update_health.py、templates/research.html|2|
|QP-100 稿件适配与用例|draft_format.py、research_context.py、tests/test_draft_formats.py|research.py、drafts.py、static/research.js、static/review.mjs|1.5|
|QP-101 联合验收|tests/test_r17_release.py、docs/phase-acceptance-r17.md|docs/research.md、docs/STATUS.md、docs/roadmap.md|1|

**执行顺序**　93 → 94 → 95 → 96 → 97 → 98 → 99 → 100 → 101。合计 14 人日。若需分两次交付，可先交 93 至 96，余项继续单独排期，不能将部分完成写成整轮通过。

### Task 93: QP-93 · 固定可比较的 R16 对照

**接口**　`tools/check_imports.py` 提供 `measure(root: Path) -> dict`。输出模块数、互相直连的无序模块对、强连通分量成员。回放工具接受 `--output <新目录>`，记录版本、锁文件摘要、样本编号和规范化结果。

- [x] 在 `tests/test_r17_baseline.py` 新增 `test_dynamic_import_edges` 和 `test_replay_rejects_missing_case`。函数体内相对导入构成的三节点环必须检出，缺一个回放用例必须非零退出。运行 `uv run --locked pytest -q tests/test_r17_baseline.py`，确认工具缺失。
- [x] 从 R16 双仓标签在仓库外建立只读对照。以 AST 遍历包内所有 Python 源文件，包括子包和函数体。基线精确断言 `(modules, largest_scc, mutual_pairs) == (57, 23, 10)`。另检查绝对包内导入，禁止绕过统计。
- [x] 用同一工具和锁定环境分别加载两版源码，输出实际加载路径与源码摘要。生成无留题、三题冻结、含修订三组。第三组沿用第一组，倒数第 3 期首个代码收盘改成 103 后发布，确认两份依据已落盘。保留四题预览、审校结果、归档字节及五格式旧稿。路径、随机文件名、运行时令牌不参与结果比较。
- [x] 执行 `uv run --locked python tools/check_imports.py` 和 `uv run --locked python tools/replay_r17.py --output var/r17/before`。确认执行的是对照源码，基线输出不可覆盖。使用新版工具路径配合隔离的 R16 包，记录实际 import 路径，防止可编辑安装悄悄指向候选版。运行上述测试至全绿。

### Task 94: QP-94 · 拆开十对反向依赖

**接口**　下列名称和参数沿用 R16。调用方先切换到新模块，再保留旧入口的单向导出。所有旧测试可继续导入原名。

|迁移目标|源函数和必须切换的调用方|
|---|---|
|`common.py`|从 quotes 移出 `ZONE, checksum(data)`。切换 research、drafts、facts、followup、history_groups、cross_section、market、market_refresh、market_recheck、market_revisions、watchlist 的通用引用。保持 JSON 序列化字节规则|
|`market_rules.py`|从 market 移出 `board(code), eligible(code), daily_rows(rows, day, reference)`，从 followup 移出 `rising(rows)`。切换 depth、lenses、turnover、cross_section、history_groups、drafts、market_recheck。保证纯规则不导入行情采集器，交易所映射从 stock_names 拆出|
|`market_store.py`|抽取 `load(root: Path) -> dict \| None`，统一权限和摘要核验。market 保留默认根目录包装，market_refresh 不反向导入 market|
|`quote_data.py`|迁移 `normalize(rows, start, end, codes)` 和 `fetch(client, codes, end, fetched)`，watchlist 直接调用，quotes 保留入口兼容|
|`turnover_rules.py`|从 turnover 抽取 `CUTS, transition_totals(pair, left, right)`。cross_section 和 turnover 单向依赖此模块。不得引入返回 turnover 的路径|

- [x] 写 `test_no_package_cycles`、`test_rules_have_no_web_or_disk_imports`。在 R16 先看到 10 对双向依赖。保存有向边列表，评审时逐对核销。
- [x] 按表逐组迁移，每次复跑导入图和相关旧用例。摘要、时区跨日、涨跌集合、板块边界、Decimal 并列和空交集均与旧实现逐项比较。保持原有测试替换点有效。把 stock_names.exchange 的纯映射一起迁移并在原处兼容导出，避免 market_rules 反向依赖下载目录的代码。
- [x] 运行 `uv run --locked pytest -q tests/test_import_boundaries.py tests/test_research_facts.py tests/test_market_lenses.py tests/test_turnover_context.py tests/test_cross_section.py tests/test_history_groups.py tests/test_watchlist.py tests/test_market_refresh.py tests/test_market_recheck.py`。双向对、含两个及以上模块的强连通分量均为 0。若达不到，列出剩余路径，不能只报告模块数量下降。

### Task 95: QP-95 · 分别判定两路执行结果

**接口**　`update_result.py` 定义不可变的 `UpdateResult`，字段见 A。提供 `run_updates(*, now: datetime, manual_watch: bool = False) -> dict[str, UpdateResult]` 和 `exit_code(results: dict[str, UpdateResult]) -> int`。保留 `market.update` 和 `watchlist.update` 的既有调用返回契约，新增按本次调用生成结果的内部入口。两个入口仍分别使用自己的锁。

- [x] 写 `test_market_failure_watch_success`、`test_prior_failure_skipped_now`、`test_busy_does_not_replace_owner` 和 `test_cli_diagnostic_allowlist`。先用模拟市场 failed、自选 ok 复现 R16 退出 0，再断言退出 1 且自选执行一次。模拟响应含假凭据、问题、证券、路径和供应商文本，均不得进入 stdout、stderr 或新增诊断文件。
- [x] 用稳定的原因码和阶段枚举区分目录、核心日线、可选回查、核验、冻结、发布、状态落盘与锁竞争。捕获明确的 `LockBusy`，删除自选调度对中文错误文案的匹配。每一路独立捕获失败，关闭一路不能跳过另一路。保留 R16 状态字段和原有数据文件的必要业务内容。
- [x] 运行 `uv run --locked pytest -q tests/test_update_result.py tests/test_watchlist.py tests/test_market_recheck.py`。将 7 种结果做 49 组组合表测，并另测 `--now`、空名单和跨午夜。仅在隔离 HOME、空配置下运行 `uv run --locked quantpact quotes-update --json`，预期两路均 skipped 且退出 0，禁止向正式上游发请求。

### Task 96: QP-96 · 按已落盘文件恢复状态，分别展示可用性

**接口**　`update_health.py` 提供 `inspect_health(market_root: Path, watch_root: Path, *, now: datetime) -> dict`，只读。复用现有页面授权和响应头，增加 `POST /api/update/health`。启动或下次检查的修复逻辑与只读查询分开。旧版独立页面缺另一根目录时返回未配置。

- [x] 写 `test_stale_published_date`、`test_crash_after_replace`、`test_watch_owner_died`、`test_bad_state_preserves_budget`。构造已发布状态日期与实际批次不一致、原子替换前后中止、有效持锁者和损坏状态。先验证 R16 会读出旧日期。
- [x] 市场按实际摘要、任务号和截止日核对。自选以已验 record 为准，只有重新取得写锁才判定 running 已中断。无法核验配置时禁止推断自动开关或补发当日额度。状态写失败但新批已发布要显示“数据已生效，状态待修复”，禁止重新采集来修状态。
- [x] 在数据中心展示双路信息，自选页只显示自身摘要。异常卡片说明仍可使用的日期与下一步。诊断失效不清空有效研究页面，真实行情文件损坏仍拒绝引用。避免首页重复读整批，必要时仅点开数据中心后查询。保留最近修订、逐日来源和未完成提示。
- [x] 运行 `uv run --locked pytest -q tests/test_update_health.py tests/test_market_refresh.py tests/test_market_revisions.py tests/test_watchlist.py`。10 次真实子进程中止及重启，无永久运行中、开关反弹或额外请求。另测未授权请求 403 和三种屏宽的日期提示。

### Task 97: QP-97 · 保存有明确身份的检查点

**接口**　`checkpoints.py` 提供 `capture(root: Path, batch: dict, record: dict, *, reason: str, now: datetime) -> str`、`read_checkpoint(root: Path, checkpoint_id: str) -> dict` 和 `list_versions(root: Path, body: dict, *, limit: int = 20) -> list[dict]`。写入函数要求调用者已持市场锁，不再套锁。

- [x] 新增 `test_three_saves_and_manual_mark`、`test_periodic_failure_keeps_saved_version`、`test_duplicate_export_reuses_source`。模拟同稿三次保存，主动标记 v2，当前 v3 仍可读取 v2。强制写失败后草稿版本仅递增一次，成功与保护失败分两项反馈。
- [x] 使用 `market/checkpoints/<槽位摘要>/<检查点摘要>.json` 和 `market/checkpoint-sources/<批次摘要>.json`。目录 0700、文件 0600，只接受小写 64 位十六进制标识，防止路径穿越、链接和覆盖。先验来源再提交索引或记录，未完成文件不可见。相同稿件、版本、内容和同类原因重试不重复创建。一次列表只返元数据，正文按需读取。
- [x] 将周期点接在正常保存落盘后，不为冲突副本创建工作稿点。周期点失败返回保存成功及单独的保护状态，下一次按上次成功点判断。主动保留只处理已核验的当前稿。归档在完整复算和三项确认通过后、写归档前留点。允许 R16 合法的未保存 v0 直接导出，此时从已验证请求生成归档点，不伪造已存版本。更新快照工具对路径、内容摘要和来源引用的核验，补齐忽略规则。
- [x] 运行 `uv run --locked pytest -q tests/test_checkpoints.py tests/test_local_snapshot.py tests/test_research_drafts.py tests/test_save_scope.py`。验证 299、300、301 秒边界、时钟回拨、重复点击、空间不足和写入中止。100 次周期条件内保存无逐次全量复制，普通保存的三项重计算调用数均为 0。

### Task 98: QP-98 · 先对比，再恢复为新版本

**接口**　新增 `POST /api/market/checkpoints/{list,create,compare,restore}` 四个操作，复用页面授权。输入沿用日期、题型、批次、格式和当前版本，比较及恢复另需 `checkpoint_id`。返回版本、时间、保护状态和需要重审的标志，不返回服务器路径。

- [x] 写 `test_restore_preserves_newer_draft` 和 `test_stale_compare_cannot_apply`。v3 恢复 v2 后得到 v4，v3 另有恢复前点。两页都基于 v3 操作时只允许一次生效，冲突方保留输入，返回明确的版本过期原因，不声称已另存副本。
- [x] 当前编辑尚未确认时先完成保存或中止恢复。对比标题、导语、观察、结语、引用和分组选项，显示原日期与批次。恢复时在锁内重新核验当前摘要、槽位、期望版本和内容。跨批禁用覆盖，旧引用经 `copyAuthor` 处理。恢复后废弃在途旧回执、预览和确认，重试不得再增加版本。
- [x] 运行 `node --test tests/checkpoints.test.mjs tests/save-state.test.mjs` 和 `uv run --locked pytest -q tests/test_checkpoint_editor.py tests/test_research_concurrency.py`。四题各做同批、跨批、版本冲突、错误题型、改组、来源损坏。无确认覆盖、旧审校导出、错误版本提示均为 0。

### Task 99: QP-99 · 独立介质副本和可计时恢复

**接口**　保留 R16 本机命令。新增 `tools/recovery_drill.py copy --snapshot <编号> --volume <已挂载卷>` 和 `restore-check --snapshot <编号> --volume <已挂载卷> --destination <新空目录>`。校验目标卷和本机工作目录物理来源、加密状态、可用空间及目标身份，无法判断则停止复制并显示原因。绝不把密码写入命令参数。

- [x] 写 `test_missing_mount_never_falls_back`、`test_interrupted_copy_keeps_last_good`、`test_restore_never_touches_live`。模拟同物理盘不同卷、普通目录、符号链接、未加密或状态未知、设备拔出、空间不足、同名目录和篡改清单，全部拒绝。最后一次成功时间不前移。
- [x] 将快照清单、两个 Git 包、锁文件摘要与版本清单一起校验。缺失任一依赖、冻结结果、修订链、重要检查点来源时禁止标为可恢复。R16 旧快照按原有格式重新校验。只发布完整副本，复制失败不删除旧副本。数据中心仅读取写在工作数据目录外的本机私有备份回执，只显示时间、文件数、容量、时长、状态及安全原因码。无法核实副本当前在线时，明确区分“上次验证成功”和“当前可读取”。
- [x] 用独立空目录验证代码包、清单和文件字节。抽检四题、四类留题与冻结结果、改价和换员前后指标、冲突稿和归档。演练在隔离 HOME 与随机端口进行，恢复工具不得触发 LaunchAgent、上线、模型或行情请求。RTO 从选择副本开始，到上述检查通过并打开页面结束。
- [ ] 运行 `uv run --locked pytest -q tests/test_recovery_drill.py tests/test_local_snapshot.py tests/test_market_revisions.py`。另在一块可核实的独立加密介质做 3 次合成样本端到端演练，每次使用不同空目录，报告最慢值。升版前再对获准的真实快照演练 1 次，只报摘要和耗时。建议每月再演练一次，本计划不创建实际调度。

### Task 100: QP-100 · 统一稿件格式和研究入口

**接口**　`draft_format.py` 提供 `resolve_format(body: dict) -> str` 和 `adapt_request(body: dict) -> dict`，不得原地改正文。将 research.py 的 `checked_batch`、`current`、`context` 核心提到 `research_context.py`，对应接口显式传 `root: Path, body: dict`，返回批次、独立研究视图或视图与选题。HTTP 层保留授权及错误码，纯用例不依赖 FastAPI。

- [x] 写 `test_legacy_flag_matrix` 和 `test_equivalent_format_same_slot`。覆盖四个旧开关 16 种布尔组合，旧三开关 8 种组合和单独 issue15 合法，issue15 混开其余 7 种拒绝。另测未知格式、非布尔值、新旧冲突和旧档缺字段。
- [x] 将保存、恢复、预览、导出、选项与检查点共用同一解析器。更新浏览器发送显式格式和丢回执读回校验，旧前端仍可提交合法请求。确认 `series + lead` 和 `series + lead + feature` 与 R16 读取相同槽位。历史分组题仍仅支持 issue15。
- [x] 运行 `uv run --locked pytest -q tests/test_draft_formats.py tests/test_series_editor.py tests/test_lead_editor.py tests/test_cross_editor.py tests/test_history_editor.py tests/test_save_scope.py tests/test_research_concurrency.py` 和 `node --test tests/*.test.mjs`。完成至少 60 组有结果的跨版回放，五格式各不少于 8 组，四题各不少于 5 组。有效结果的正文、事实、引用、顺序、待核项和旧文件路径一致。缺证据时明确拒绝，不能通过自动重算填补原始证据。

### Task 101: QP-101 · 联合评审和放行

**接口**　`tools/replay_r17.py --output var/r17/after --compare var/r17/before` 输出逐场景对照、调用次数、版本与计时。失败和未执行都必须保留。真实介质结果单列，测试记录仅保存脱敏汇总。

- [x] 在 `tests/test_r17_release.py` 加入组合场景。市场采集被阻塞时作者保存并留点，另一页面修改同稿，自选失败，随后新批含修订且状态写中断。重启后核对两路日期、冻结依据、作者文字、恢复前点和未完成提示。禁止旧页覆盖或导出。
- [x] 从同一台机器的 R16 和候选版本分别生成对照。两版串行、无其他压测，预热 5 次，每组保存 100 次，其余操作各 20 次。记录完整耗时，P95 取升序第 ceil(0.95 × n) 项。浏览器另测四题各 10 次，三种屏宽 320、768、1440。若超线，保留首次结果并重新完整对照。
- [x] 完成以下命令与第五节验收表。原 489 个 Python 用例、13 个 Node 用例逐项保留并通过，新增全部通过。正常样本六项为 `[5,2,2,1,4,2]`，故障样本六项 NOT_READY、无业务值，REST 和 MCP 一致。

```sh
uv run --locked pytest -q
node --test tests/*.test.mjs
uv run --locked python tools/check_imports.py
uv run --locked python tools/replay_r17.py --output var/r17/after --compare var/r17/before
uv run --locked quantpact verify --sample daily --day 2026-12-16
uv run --locked quantpact verify --sample fault --day 2026-12-11
```

- [x] 三条主线全部实施后统一独立评审。逐项复现并修复严重及重要问题，再跑完整回归。报告记录版本、原始样本位置、基线、最终值、失败记录、暂缓项及介质演练证明。最后更新操作手册、交付记录和路线图。

## 五、联合验收表

|编号|验收动作|建议通过线|
|---|---|---|
|A1 两路独立|49 组结果矩阵，另测单路手动、上次失败、当次跳过、空名单|两路执行次数、实际日期、结果码及退出码全部正确。任一路硬失败不得显示全成功|
|A2 状态恢复|发布前后中止、自选写入中止、持锁竞争、状态与批次不符，每类 10 次|首次可核验时恢复或明确告警。误报成功、重复发布、开关反弹、额度重置均为 0|
|A3 诊断隐私|注入唯一假凭据、证券、问题、稿件及路径标记，检查命令输出、健康接口和新增诊断记录|泄漏 0，未授权读取全部拒绝，不额外请求上游。健康接口已加载状态下 100 次 P95 ≤200 ms|
|B1 版本恢复|四题各 25 次保存和恢复，另做 20 组双页竞争及 10 次回执丢失|成功点 100% 可找回，恢复版本单调增加。静默覆盖、复制旧数字、旧审校复用均为 0。10 次操作演练每次 ≤60 秒|
|B2 快照完整|合成目录 3 次隔离恢复。逐一损坏草稿点、原批、冻结结果、修订记录、归档和清单|每次逐文件一致，抽检指标全部一致，损坏副本 100% 拒绝，正式目录写入及正式调度注册均为 0。每次 ≤5 分钟|
|B3 独立副本|独立加密介质 3 次标准演练，另测断开及中断。正式升级前再验证获准的真实快照|标准演练每次 ≤15 分钟，真实演练报告实测。超过 24 小时未保护的新增工作必须告警，缺少介质不得显示已保护|
|C1 结构|两版同一脚本扫描，人工复核延迟导入及兼容导出|10 → 0 对，最大互依组 23 → 无多模块环。无将业务逻辑集中到新巨型模块的变通做法|
|C2 旧稿与审校|60 组有效回放、16 组旧开关、四题各测改字、改组、换批、改留题、待核、取消确认|有效结果无未解释差异。题型不支持的改组按非法输入验收。失效审校允许导出次数为 0|
|G1 R16 保护|重复 R16 A1–C3 和额外修订组，实测发布锁竞争|网络未放行时保存 100/100、P95 ≤300 ms。100 次前后交错零串批。固定窗口 6 轮覆盖 22 期，每日额外 ≤4 次。修订识别、同值格式、冻结和恢复均维持 R16 标准|
|G2 性能|无留题、三题冻结、含修订分别对照 R16。单列主动留点和周期点|普通保存每组 P50 ≤65 ms、P95 ≤100 ms。触发周期点的保存另测 40 次 P95 ≤250 ms。主动留点 20 次含首次保留批次，P95 ≤1 秒。浏览器包含防抖 P95 ≤1 秒。各组首页、预览、导出 P50 增幅 ≤5%、P95 增幅 ≤10%。无留题及三题冻结首页 P95 同时 ≤750 ms|

**测量口径**　保存从发送请求算至完整应答，浏览器从最后输入算至正确版本显示“已保存”。服务端门槛按每组分别判定，不能把三组合并。首页 P50 增幅按同组候选中位数除以同机 R16 中位数再减 1，P95 同理。已有 R16 数字只作参照。双路诊断计时包含读文件和核验，不得只测内存对象。误改恢复的 60 秒采用固定脚本从打开列表、对比指定版本、确认、重载到逐字段校验，真人寻找正确历史稿的耗时单列。

**放行判定**　A、B、C、G 全绿且独立介质实证齐备才建议整轮通过。缺少介质时可记录“代码与模拟验收通过，独立恢复待验”，不把同盘副本算成独立备份。静默丢稿、混批、错误审校、诊断泄漏、故障掩盖、恢复不一致或回查超额任一出现即停止放行。仅性能越线时分别报告功能结论和性能未通过。

## 六、切换、回退与待确认项

**切换**　验收后另行确认固化。先停写，保留当前两仓版本和 R16 快照，用兼容新旧结构的工具备份并隔离演练。一次切换前台和调度，保留原开关，历史回查默认仍关闭。不要在本轮评审期动正式端口或调度。

**回退**　诊断异常时停用新增展示并以已验批次为准。检查点异常时禁用恢复和新保护写入，保留普通保存及明确告警。若完整性、审校或兼容性失守，停止相关写入，保留最新目录及全部新证据，使用独立 R16 副本验证后再决定切回。不得用旧快照直接覆盖新稿。

**实用观察**　利用 R16 尚在进行的观察记录作为对照，不假定已经完成十日。R17 切换后另记十个新观测日的双路日期、真实失败与恢复次数、首页和保存耗时、检查点占用、最近独立副本年龄和实际恢复时间。未遇到的事件标“未观察到”。重新评估首页优化和普通滚动日期清单，暂不增加跨批分析缓存。

**建议确认**　是否接受 14 人日预算、5 分钟周期点与重要操作单独留点、独立加密介质作为完整放行条件，以及三项全部完成后统一评审验收的执行方式。
