# 第十九轮 · QuantPact 自选历史完整性与并发编辑优化实施计划

> **执行说明**　2026-12-23 用户确认后在独立副本实施。三条主线已通过统一评审及用户验收，见[固化与恢复手册](../../baseline-r19.md)。执行记录见[联合评审报告](../../phase-acceptance-r19.md)。以下为原定要求，用复选框记录进度。三条主线全部完成后做一次统一评审和验收。

**目标**　自选刷新不再静默丢掉已收录日期，取数期间可以修改名单和开关，导出分析期间可以保存草稿，最终归档仍与作者确认的稿件一致。

**架构**　保持本机文件存储和跨进程文件锁。自选增加独立采集锁，写入前校验任务归属与数据完整性。导出把纯分析移到市场写锁外，在锁内复核当前批次和可变证据，复用现有审校规则。

**技术栈**　Python ≥ 3.11、FastAPI、HTTPX、fcntl、JSON、Jinja2、原生 JavaScript、pytest、Node。复测固定 Python 3.13.12 和 R18 的 uv 锁文件。

**依据**　[R18 架构评审 §5–6](../../architecture-r18.md#tests) · [离线复现](../../architecture-r18-probes.md) · [正式 R18](../../baseline-r18.md) · [R16](../../phase-acceptance-r16.md) · [R17](../../phase-acceptance-r17.md) · [R18](../../phase-acceptance-r18.md) 验收记录。

## 一、决策摘要

| 主线 | R18 已复现的问题 | 本轮最重要的通过条件 | 建议工作量 |
|---|---|---|---:|
| A · P0 自选历史完整性 | 两只都少同一个中间日，32 日变 31 日仍报成功 | 旧记录不变，指出缺日并可正常补回。新增日不能掩盖丢日 | 1.5 人日 |
| B · P1 取数期间编辑 | 暂停取数后，10/10 次合法编辑返回 409。手动刷新还会禁用页面编辑 | 阻塞期间 100/100 次有效编辑在放行前落盘，P95 ≤ 300 ms。旧任务零覆盖 | 2.5 人日 |
| C · P1 导出期间保存 | 暂停导出分析后，10/10 次保存返回 MARKET_BUSY | 50/50 次有效保存无需等待分析完成。旧审校不得导出。正常归档逐字节一致 | 2 人日 |
| G · 联合验收 | 现有浏览器重试可能掩盖单次锁冲突 | 原回归、并发、故障、性能、恢复和真实浏览器交互一起交证据 | 1.5 人日 |

合计约 **7.5 工程人日**，是工作量估算。先复现 R18 并建立计时入口，再按 A、B、C 实施，最后在同一候选树验收。A 与 B 共用自选提交逻辑，C 独立验证。局部测试通过只代表可以继续开发。任何主线缺失、强制项失败或证据不完整，整轮暂不通过。

### 全局约束

- 对照为两仓 `baseline/2026-12-23-r18`，QuantPact `b01e890e0284`，DatumPact `a0b46966784e`。此前评审文档尚未入标签，执行时显式带入文档与计划并单独记录，基线源码保持原样。
- 继续使用独立本地副本与独立虚拟环境，不关联 worktree。对照与候选各用一个副本，数契同级依赖固定。临时 HOME、随机回环端口、合成行情与模拟提供方。正式 8788、登录任务、开关、凭据、市场批次、真实稿件和已有备份均保持不变。
- 维持单用户、最多 100 只、45 个自然日、至少 20 个观测日、默认请求间隔 1.25 秒、现有重试上限和北京时间 16:30、17:30、19:30 三个自动时段。保留手动刷新和交易日历未核验提示。
- 保留 R16 市场锁边界、回查默认关闭与每天额外最多 4 次预算，R17 诊断、版本恢复及旧格式兼容，R18 的 R17 查询机制。六产品、DPR、模型、依赖锁和调度频率不变。
- 暂缓快捷提问提速、长期版本索引、批量查询、独立介质实测。此次不接入真实交易日历，不重建已经丢失的历史，不自动修改真实用户数据。
- 用户确认实施后再开始写代码。用户验收、版本固化、本机备份与隔离恢复、正式切换另行确认。本计划中的所有目标值均待执行验证。

### 统一评审重点

1. 记录总数相同仍可能换掉中间日，只有真正滚出交集的日期能正常消失。见 A1。
2. 上一次数据已到目标日，今天重新取数却出现缺日，诊断仍应显示待核。见 A2。
3. 名单 A → B → A、自动开 → 关 → 开，旧任务可能迟到成功或失败。见 B1。
4. 刷新结束和 15 秒轮询可能在编辑框尚未关闭时强制跳页。见 B2。
5. 导出计算期间，当前日期没变但草稿、留题、修订依据或批次已变化，必须阻止旧审校落盘。见 C1、C2。

## 二、变更边界与接口

下表文件均相对 QuantPact 根目录。编号接续上一轮 QP-107。新增模块限制在职责明确的边界，既有 API 路径和 R18 数据结构尽可能保持兼容。

| 编号 | 主要文件 | 责任和拟定接口 |
|---|---|---|
| QP-108 · A1 | `src/quantpact/quote_data.py`、`watchlist.py` | 新增纯函数 `missing_observations(previous: dict | None, candidate: dict) -> tuple[str, ...]`，仅由自选在校验合格的记录之间调用 |
| QP-109 · A2 | `watchlist.py`、`quotes.py`、`update_health.py`、`update_result.py`、`templates/watchlist.html`、`static/health.mjs` | 在已有失败状态下增加原因 `history_gap`，保留实际截止日，网页、健康诊断与本次任务输出一致 |
| QP-110 · B1 | 新增 `src/quantpact/watch_refresh.py`，调整 `watchlist.py`、`update_health.py`、`update_result.py` | 采集锁、不可变任务标识和归属判定。`watchlist.update`、`save` 保持原签名。锁模块不反向导入自选业务 |
| QP-111 · B2 | `quotes.py`、`templates/quotes.html`、`static/watchlist.js`、新增 `static/watch-state.mjs`、`templates/watchlist.html` | 区分刷新与提交，管理刷新回执、编辑版本及轮询，延用原名单和刷新接口 |
| QP-112 · C1 | `src/quantpact/market_store.py`、`research_context.py`、`research.py` | 加入限单请求使用的已校验批次与纯分析结果，普通预览与导出共用一套组稿、事实和审校逻辑 |
| QP-113 · C2 | `research.py`、`static/research.js`、`static/review.mjs`、`templates/research.html` | 复核、创建检查点、归档和用户提示。保留错误码与自动重试边界 |
| QP-114 · G | 新增 `tools/benchmark_r19.py`、`tests/test_r19_gate.py`、`docs/phase-acceptance-r19.md`，更新 `docs/research.md` 和 `docs/STATUS.md` | 证据完整性、性能对照及联合结论。执行时再创建验收报告 |

下文各任务采用先失败再修复的顺序。测试命令在候选根目录、已启用隔离虚拟环境执行。每项完成定向验证后仅在独立副本提交列明文件，记录提交号。所有验收数据留在副本的 `var/r19/`，不提交工作数据。

## 三、主线 A · 自选历史完整性

### Task 1: A1 · QP-108　按日期集合保护已有记录

**提交规则**　先沿用代码、日期、数值、重复行、逐日全员、至少 20 日和截止日不回退校验。对于准备替换旧记录的候选，执行以下比较。实际传入值必须是当前名单对应的记录。

```text
交集下界 = max(旧请求开始日, 新请求开始日)
交集上界 = min(旧请求结束日, 新请求结束日)
应保留 = 旧记录中落在上述闭区间的日期集合
待核日期 = 应保留 − 候选实收日期集合
```

- 首装、无可比记录或区间无交集时，待核集合为空，继续原有校验。不能据此认定无缺失。
- 同名单重排、删除成员后能够完整投影的缓存，按当前名单投影结果比较。新增成员导致无可用记录时，不拿不同池的日期强判本次覆盖。刷新期间发生任何编辑，先按 B1 作废旧任务。
- 已有日期的合法价格更正和补日按原规则接受。候选最新日仍落后目标日、但比旧快照更新的分支也必须过保护。合法过期按请求区间判断，不能用返回的最早日期定义交集。
- 同一日期所有成员都缺失时，保留完整旧记录，允许再次获取。重复返回空缺不能自行认定休市。若提供方正式撤销某日且本机没有可核验证据，继续显示待核，直到补回或该日滚出窗口。无法自动确认撤日是本轮明确限制，不提供跳过校验按钮。

**测试与步骤**

- [x] 新建 `tests/test_watch_history.py`。用评审附录的固定 2026-01-06、两只、45 日合成输入，新增下列端到端断言，先验证 R18 的替换缺陷。

```python
def test_whole_day_missing_keeps_record(watch_case):
    before = watch_case.refresh()
    assert len(before["record"]["days"]) == 32
    after = watch_case.refresh(omit_all={"2025-12-29"})
    assert after["status"] == "failed"
    assert after["record"] == before["record"]
    assert after["last_success_at"] == before["last_success_at"]
    assert watch_case.refresh()["status"] == "ok"
```

- [x] 在同文件实现 `watch_case` 临时目录和模拟行夹具。运行 `python -m pytest -q tests/test_watch_history.py`，确认原行为是 `ok` 且落盘 31 日。补写下表参数用例。
- [x] 实现上述纯函数与写入保护。返回升序、无重复 ISO 日期。记录复用只读，不补零、不拼接两批、不改固定样本池。
- [x] 运行 `python -m pytest -q tests/test_watch_history.py tests/test_watchlist.py tests/test_quotes.py`。全部通过且逐例从磁盘重新读取。提交 `QP-108 protect overlapping watchlist dates`。

| 验收输入 | 预期结果 |
|---|---|
| 同一天只缺一只、重复行、越界、少于 20 日、上游日期回退 | 保留原记录，原校验仍能阻断 |
| 两只同时缺中间日、多个非连续日、交集第一日、旧窗口最后一日但新日已到 | 所有可能替换路径均被拦截，缺日集合准确 |
| 新增一日同时丢一日，总数不变或增加 | 按缺失日期拒绝，不能以总数通过 |
| 目标日尚未到齐但实际日推进，另有整日缺失 | 不得从等待分支写入不完整记录 |
| 正常向前滚动、周末、本来没有记录的日期、无交集、首装 | 不虚构待核日期，正常滚出时仍可更新 |
| 仅价格变动、缺日补回、成员重排、缩减、扩充、清空 | 内容更正可接受，补回后解除警告。名单和数据始终一致 |

### Task 2: A2 · QP-109　失败可见、可重试、可恢复

- [x] 先在 `tests/test_watch_history.py`、`tests/test_update_result.py`、`tests/test_update_health.py` 增加 `test_gap_even_when_current`、`test_gap_survives_restart_and_skip`、`test_recovery_clears_gap`。分别断言 `reason == "history_gap"`、重启及同一时段跳过后上次缺日仍可见、完整补回后警告清除。
- [x] 用 `python -m pytest -q tests/test_watch_history.py tests/test_update_result.py tests/test_update_health.py` 确认旧输出缺少原因或显示正常。
- [x] 复用 `watch.json` 的 `status="failed"` 和 `stage="validation"`，增加可选 `missing_days: list[str]`。只接受有序、唯一、属于保留记录的日期，缺省按旧格式读取。只改本次尝试与诊断，旧 `record`、实际截止日和上次成功时间不动。失败原因由结构化字段生成，禁止解析提示文字。若后续网络失败，单独保留未解决缺日警告。正常补回或滚出后清除。无可比记录或清空名单时不沿用旧池警告。
- [x] 在自选页、健康面板和手动刷新结果中显示“自选历史待核，缺少 2025-12-29，已保留截至 2026-01-06 的记录。可重新更新。”多日给出数量和可查看的日期。任务报告只存原因、计数、阶段与日期，不写证券代码、稿件、凭据或上游原文。
- [x] 本次缺日任务退出码为 1，计划任务跳过仍报告本次跳过，历史警告继续显示。旧数据已到今天也不能把异常显示为健康。允许手动重取，自动时段只按原资格重试，不反复耗用配额。
- [x] 重跑上述测试和 `python -m pytest -q tests/test_watchlist.py tests/test_local_snapshot.py`。R18 无字段样本、带警告样本及隔离恢复均能读回，损坏输入被拒绝。提交 `QP-109 expose watch history gaps and recovery`。

## 四、主线 B · 自选采集与编辑解耦

### Task 3: B1 · QP-110　独占采集，短时提交

**并发协议**　`watch_refresh.py` 提供 `collection_lock(root: Path)` 上下文、冻结的 `Attempt` 数据类及 `owns(row: dict, attempt: Attempt) -> bool`。只有采集和启动恢复可以同时申请两把锁，顺序固定为采集锁 → 状态锁。编辑只取状态锁。目录位置和权限按现有私有目录规则检查。

| 阶段 | 持锁范围 | 必须完成的判断 |
|---|---|---|
| 领取 | `watchlist/collector/.refresh.lock` 与原 `watchlist/.refresh.lock` | 读当前名单、资格、时段与手动 revision，登记唯一 attempt_id、revision、有序代码、automatic、目标日、时段和运行状态。重复任务不发请求 |
| 获取 | 只持采集锁 | 目录获取、逐只请求、分页、限速、退避和规范化在编辑锁外。候选暂存在内存，目录缓存不改名单或日线 |
| 编辑 | 只持状态锁 | 先校验 revision。每次有效提交旋转 revision。编辑期间原采集失效，同一笔写入撤销旧运行标记。按当前名单原规则保留可用投影或显示待刷新，不能把旧行情配给新名单 |
| 提交 | 采集锁和状态锁 | 重新读取 `watch.json`，核对运行归属及全部登记字段。仍属于本任务才做 A1 比较和单次原子替换。成功、等待、失败、异常清理全部走相同归属判断 |
| 迟到或中断 | 所有权优先 | 过期任务只报告 `skipped / superseded`，不得重写新状态、错误、开关、时间或时段。提交暂时拿不到状态锁时最多等待 2 秒，每 50 ms 再试，超时标记本次未确认，不再次取数 |

**几个必须明确的选择**

- 页面只切换自动开关也算一次编辑，所有旧任务同样失效。只改开关且原有数据有效时继续展示，保留同名单未解决警告。名单真正改变时按原逻辑重算时段资格。不引入并发取数或第二套调度。
- 任务仍在外部请求中时，不强行中断网络连接。即使其最后成功，也不能发布旧结果。对仍需行情的新名单，页面明确显示已保存、等待刷新，允许旧任务结束后手动更新。自动关闭时不得为了补偿旧任务擅自恢复定时更新。
- 健康只读检查结合采集锁和当前任务判断。启动恢复按统一顺序非阻塞取锁后再回读，活跃任务不能标成中断。旧版仅持根锁或缺少 attempt_id 的运行记录也要兼容。没有持锁者且状态仍运行时，标为中断，保留有效行情和原开关。重复启动不重复发布。

**步骤及测试**

- [x] 新建 `tests/test_watch_concurrency.py`，使用独立进程和事件同步。先测 `test_edit_while_collecting`，在模拟目录、单只日线和退避位置暂停，断言 `response.status_code == 200`、`read(root)["revision"] == response.json()["revision"]`，读盘成功后才放行。看门狗超时算失败，不用固定睡眠猜进度。
- [x] 运行 `python -m pytest -q tests/test_watch_concurrency.py -x`，确认 R18 在相同屏障给出 409。添加 `test_aba_discards_success_and_error`、`test_two_collectors_one_fetch`、`test_dead_owner_keeps_record`。断言旧任务归来前后 `watch.json` 字节不变，同时只有一名采集者发请求。
- [x] 按表落实锁顺序、任务标记、短时写入和过期返回。更新健康检查与调度报告，保留原 `LockBusy`、重复时段、关闭自动和手动更新行为。
- [x] 运行 `python -m pytest -q tests/test_watch_concurrency.py tests/test_watch_history.py tests/test_watchlist.py tests/test_update_health.py tests/test_update_result.py`。覆盖手动与定时互抢、同版双写只能一人成功、改后改回、清空、自选新增、关后重开、跨时段、写入失败。提交 `QP-110 isolate watch collection and guard publication`。

**定量验收**

| 试验 | 次数与通过线 |
|---|---|
| 上游暂停时合法编辑 | 目录 20、日线 60、退避 20。各处手动和定时各半。共 100 次，含只改开关、改成员和 100 只上限。100/100 等待放行前单次请求成功且重读匹配，整体及三个分组 P95 均 ≤ 300 ms |
| 过期结果 | 上述 100 次中模拟迟到成功 50、迟到失败 50，最终旧写入 0、误报当前成功 0、开关反弹 0 |
| 并发刷新与合法冲突 | 额外 20 组并发刷新，仅一份请求序列。20 组同 revision 双编辑，各一成功一明确 409，不能把这些预期冲突计入 100 次有效编辑 |
| 强制中断 | 登记后、请求中、提交前、替换后各 5 次，共 20 次。重启两遍，记录只能为完整旧版或完整新版，零半写、零误判活跃任务、零重复发布 |

### Task 4: B2 · QP-111　用户在同一页面也能编辑

- [x] 在 `tests/watch-state.test.mjs` 建立 `refresh keeps editing enabled`、`old reply cannot navigate`、`poll respects dirty dialog`，先运行 `node --test tests/watch-state.test.mjs` 确认现有页面缺少状态隔离。
- [x] 在 `static/watch-state.mjs` 提供 `canNavigate({dialogOpen, dirty, saving, requestedRevision, currentRevision}) -> boolean`。只有未开窗、没有未提交输入或保存且版本一致时允许刷新回执跳转。轮询也检查请求发起和返回两端的编辑状态与本地请求序号。
- [x] 将 `watchlist.js` 的共享 busy 拆为刷新中、保存中和编辑中。取数仅限制重复刷新。保存成功立即采用新 revision、名单和开关，重新打开编辑框不能恢复旧值。旧请求回执不得触发跳页或盖掉新提示。重复点击、名单冲突和未确认回执保留用户输入，禁止静默覆盖另一页。
- [x] 新名单无数据时保留现有保存后刷新体验。若上一任务尚未结束，区分“名单已保存，行情待更新”和“保存失败”。过期手动刷新返回可识别的 409，现有调用方仍能读到 `detail`。同步检查 `templates/quotes.html` 和前端资源引用，验证无旧脚本混用。
- [x] 重跑 Node 测试及 `python -m pytest -q tests/test_watchlist.py tests/test_quotes.py`。真实浏览器 320、768、1440 像素各测手动刷新中编辑、后台更新中切开关、编辑框中轮询、双页冲突、先保存后旧请求返回、空名单，合计 18 个场景全部通过。提交 `QP-111 allow watch edits during refresh`。

## 五、主线 C · 导出分析期间保持可写

### Task 5: C1 · QP-112　把纯分析移出市场写锁

**现状**　`/api/market/export` 在 `refresh_lock(root)` 内调用完整 `preview`，其中包含 `market.analyze`。评审测得的约 408–429 ms 为导出端到端 P50。先单独测真实持锁时间，区分等待、计算、复核和归档。

**拟定实现**

1. 锁外读取。将 `market_store.load` 的来源、路径权限、JSON 和摘要校验提取成共用逻辑。新增 `load_verified(root: Path) -> tuple[dict, bytes] | None`，返回从同一次读取核验得到的批次和原始字节。现有 `load` 对外行为不变。
2. 锁外计算。`research_context.prepare_export(root: Path, body: dict) -> PreparedExport` 核对请求摘要与所选日，对通过验证的同一批次调用一次 `market.analyze`。仅在本次请求内保留原始字节、已解析数据、日期及纯分析结果。禁止来自 HTTP 的预计算对象、跨请求共享和全局缓存。
3. 锁内复核。`market_store.require_same_source(root: Path, raw: bytes) -> None` 重查路径、文件类型、权限并逐字节比较当前 `latest.json` 与已验证原文。变更、缺失、符号链接和读取失败都拒绝。日期、文件大小、修改时间或文件内的摘要字段单独相同均不足以复用。相同内容被重新序列化也保守要求重新预览。
4. 锁内完成上下文。`research_context.finish_export(root: Path, body: dict, prepared: PreparedExport) -> tuple[dict, dict]` 核对本次日期和摘要，重新读取修订证据、回查提示、有效留题与冻结结果，计算选题和顺序，按原格式取题。与普通预览走同一组稿与 review 生成函数。保留原五种格式、版本 0 首稿规则和已有错误语义。
5. 锁内复核实际持久化草稿版本及编辑值、待核项、review 和三项严格布尔确认。只有全部匹配才进入归档。任何一步不确定均拒绝，不能直接使用浏览器预览正文。保持 R18 正常输入的审校摘要不变。若发现旧摘要不足以绑定会影响正文的证据，按正确性阻断处理，提交差异和兼容方案后再修改验收口径。

**步骤及测试**

- [x] 新建 `tests/test_export_concurrency.py`，用独立进程在真实导出进入分析时暂停。先验证下列保存优先场景。夹具准备同一稿件的有效 v1 预览和三项确认，以不同进程申请同一目录的文件锁。

```python
def test_save_wins_during_analysis(export_case):
    with export_case.pause_analysis() as job:
        saved = export_case.save_next_version()
        assert saved.status_code == 200
        assert export_case.read_version() == 2
    assert job.result().status_code == 409
    assert export_case.new_editions() == []
    assert export_case.new_export_points() == []
```

- [x] 运行 `python -m pytest -q tests/test_export_concurrency.py -x`，R18 应先返回 409。另测 `test_source_replaced_same_day` 和 `test_same_size_modified_content`，验证新实现不依赖元数据或声明摘要。
- [x] 实现上述五步，共用普通预览和导出的动态上下文及审校代码。时间探针只装在隔离测试中。正常导出完整分析恰好一次，持锁阶段调用次数为 0。
- [x] 运行 `python -m pytest -q tests/test_export_concurrency.py tests/test_research_concurrency.py tests/test_research_drafts.py tests/test_draft_formats.py tests/test_market_revisions.py`。全部通过，原有换批、格式拒绝和事实校验不弱化。提交 `QP-112 move pure export analysis outside the writer lock`。

### Task 6: C2 · QP-113　以最终复核和归档为成功依据

**并发裁决**　以锁内提交顺序为准，不能用请求开始时间决定谁赢。更改与本稿无关的设置，不应让有效审校无故失效。

| 交错场景 | 次数 | 强制结果 |
|---|---:|---|
| 暂停导出分析，另一页先保存 | 50，四题各 12 次，另 2 次含冻结留题 | 50/50 次合法保存首次请求在放行前成功并落盘，保存 P95 ≤ 300 ms。旧导出全部 409，无新增正式稿或导出检查点。重新预览后可成功导出 |
| 分析完成至最终复核之间改变依据 | 50，五类各 10 次 | 同日换批、影响本稿的留题变化、稿件恢复到旧内容但版本递增、修订依据丢失或损坏、当前批次内容篡改均拒绝。不得生成检查点和下载成功响应 |
| 导出先取得最终提交锁 | 20，四题各 5 次 | 导出内容与此前合法预览一致。锁内竞争允许返回明确的写前忙，放行后同请求可正常保存一次，已归档原稿保持不变 |
| 无冲突正常导出 | 三种负载各 20 次以上 | 逐次比较预览 UTF-8 字节、响应、归档和对应来源，检查点按既有去重规则可追溯。相同版本重复导出不得破坏旧归档 |

**步骤及测试**

- [x] 新建 `tests/test_export_integrity.py`。对缺一个确认、非布尔确认、正文改字、待核数字、旧 review、检查点失败、来源缺失、写盘中断、响应丢失分别注入。断言无效审校不写入，未完成归档不得返回成功，丢回执后既有完整归档可核对。
- [x] 运行 `python -m pytest -q tests/test_export_integrity.py tests/test_export_concurrency.py`，记录原实现在并发和中断位置的实际结果。补充 `tests/save-state.test.mjs` 的锁忙、失效、未确认三类分支，先用 `node --test tests/save-state.test.mjs` 检查旧提示。
- [x] 最终复核通过后，保留导出检查点和已校验的来源。若已存在同名批次依据，先确认内容与当前核验一致。正文使用同目录私有临时文件，完整写入后按唯一名称原子发布，任何失败不得留下半篇正式 Markdown。仅清理本次确属自己的未发布临时文件。已写成的合法检查点或来源可保留，不得删除旧依据。
- [x] 覆盖写入时异常和进程中止。核对 `tools/local_snapshot.py` 对残留文件的处理。优先复用已有私有暂存约定。如须调整，仅精确识别本次暂存名称及目录，用 `tests/test_local_snapshot.py` 证明相似未知文件和链接仍会被拒绝。因进程被终止导致 `watchlist/` 下原有 `.qp-write-*` 暂存文件残留时，也必须在确认无写入者、验证来源后处理，不能放宽对任意未知文件的拒绝。已发布后丢回执提示核对归档，禁止自动再导出。
- [x] 保留 `MARKET_BUSY` 的写前含义。将页面与服务端提示统一为“工作区正在写入，文字已保留，请稍后重试。”只有自动保存确认写前锁忙时按 150、350、700 ms 重试。过期版本、批次变动、审校失效和未确认写入都不得按锁忙重试。前端保留输入并提供重新预览路径。
- [x] 重跑本节测试和 `python -m pytest -q tests/test_checkpoints.py tests/test_checkpoint_editor.py tests/test_local_snapshot.py tests/test_r17_release.py`。完成表中交错场景，核对下载与归档。提交 `QP-113 verify export ordering and archive integrity`。

**性能门槛**　对无留题、冻结三题、含修订三组，分别比较写锁持有时间 P95。候选相对 R18 至少缩短 50%，且每组 P95 ≤ 200 ms。等待锁和持锁分别从申请、成功获取、释放三个单调时钟时间点计算。探针计时与无探针端到端计时分开。若未达标，先报告复核、留题读取、检查点保留或归档的具体耗时。不得以跳过校验、缩减输入或只报最快组的方式通过。

## Task 7: 六、QP-114 · 同一候选树统一评审与验收

### 6.1 测试先行与证据规则

- [x] 实施前先用[原始复现脚本](../../architecture-r18-probes.md)在独立 R18 对照副本保留 32 → 31、两类 409 和环境记录。原脚本断言的是旧现象，只运行于对照。候选使用上文新增正向断言。基线无法复现时，先解释差异再确定比较范围。
- [x] 新建 `tests/test_r19_gate.py`。对 `test_missing_sample`、`test_duplicate_run`、`test_wrong_tree`、`test_wrong_digest`、`test_mixed_probe_mode`、`test_invalid_duration`、`test_first_request_failed`、`test_archive_mismatch` 逐项注入负例。先运行 `python -m pytest -q tests/test_r19_gate.py`，确认判定器尚未提供或错误证据会被接受。
- [x] 新建 `tools/benchmark_r19.py`，提供 `measure --output DIR` 和 `verify --runs DIR`。`measure` 只测不注入延迟的真实锁区间，避免人为屏障污染耗时。`verify` 读取两份锁计时、两份回放输出和并发用例的独立记录。并发用例通过 `R19_EVIDENCE` 指定的目录按场景和样本编号逐条落盘，每条含预期、实际、进入屏障、请求完成、磁盘核验、放行等事件和判定。仅在候选测试启用。对照与候选使用同一份外置测量代码，导入路径显式指向被测副本。记录源码树及实际模块位置、两仓提交、锁文件、Python、机器、探针开关、输入摘要、场景、轮次、样本号、首次 HTTP 结果、持锁和总耗时、读回结果及校验标记。禁止记录凭据、稿件原文及真实名单。
- [x] 重跑判定器负例，确保缺失、重复、错配、非有限或非正计时会被拒绝。报告区分 `pass`、`fail` 和 `invalid`。只有全部客观条件有效且达标才可给出 `pass`。若附件或人工浏览器证据待补，整轮仍为待验。
- [x] 三条主线完成后冻结候选代码，单一候选提交执行全部正式验证。统一检查代码、竞态证据和用户可见交互。评审修复后重跑受影响矩阵、全量回归与最终同树性能对照。保留失败记录，不将不同源码的通过项拼在一起。

### 6.2 性能和正确性如何判定

| 编号 | 验收内容 | 硬性通过线 |
|---|---|---|
| G1 数据与并发 | A、B、C 所有表格与故障注入 | 数据错误、旧写入、误归档、错误成功、用户未提交输入被自动清空均为 0。每种阻塞都要证明另一操作在解除阻塞前已读回 |
| G2 保存与导出 | 24 期 × 5,000 只，普通、冻结三题、含修订三组 | 保存每组 P50 ≤ 65 ms、P95 ≤ 100 ms，且 P95 相对 R18 增幅 ≤ 10%。另通过 C2 持锁门槛和 B1、C2 的并发保存门槛 |
| G3 邻近路径 | 同负载首页、预览、导出 | 每组每项相对 R18 的 P50 增幅 ≤ 5%、P95 增幅 ≤ 10%。普通和冻结组首页 P95 同时 ≤ 750 ms |
| G4 写作兼容 | 五格式 × 五日期共 80 组原回放，新增四题双页、丢回执、迟到冲突和恢复 | 80/80 原回放完全一致，旧稿可读，恢复必须重新审校。原 600 ms 防抖保持不变，四题各 10 次含防抖到落盘确认合计 P95 ≤ 800 ms |
| G5 三轮回归 | 原 R16 网络屏障下 100 次稿件保存，50 组发布交错，固定 22 期回查，R17 双路 7×7 状态与版本恢复，R18 产品与完整性测试 | 原测试均通过。无新增生产请求、无上下游开关变更、无新增跨模块导入环，产品运行逻辑与 R18 一致 |
| G6 浏览器 | 自选 18 个交互场景，写稿 3 种宽度 × 4 题 | 320、768、1440 像素均可编辑与重试。下载、归档、预览一致。额外使用双页真实请求验证保存优先、导出优先及换批失效 |
| G7 本机恢复 | 正常、历史待核、强制中断后三套隔离合成目录 | 分别快照、校验、恢复到新目录。逐文件核对内容与权限，再启动隔离应用核对名单、开关、实际日、警告、工作稿、检查点、来源和归档。中断状态按启动规则对账。损坏、缺来源、未授权链接必须拒绝 |
| G8 全量 | 对照 R18 已验收的 Python 665 项及 Node 16 项，另加全部新用例 | 比对采集清单，原覆盖无丢失，新旧全过，无跳过。导入图 `mutual_pairs` 和 `groups` 均空。两仓运行依赖、六产品和数契运行时无改动 |

**计时口径**

- 写入计时从客户端首次发出本机请求到完整响应，读回核验另计且必须先于屏障放行。用原始请求统计，重试成功不能冲抵首次失败。浏览器另计从最后一次输入到已保存提示的时间。
- 无探针使用 `tools/replay_r17.py`，每组预热 5 次、保存 100 次、首页、预览、导出各 20 次。每组单独判断，禁止混算。原工具会检查既有阈值，G2 额外检查保存 P95 相对值。导出持锁另装探针，各组预热 5 次、正式 30 次，记录每次占锁与等待。
- 对照与候选相邻运行，使用同机、同负载、同锁文件、同一套计时工具。P50 取中位数，P95 取排序第 `ceil(0.95 × n)` 项。增幅按 `候选 / 对照 − 1`，缩短按 `1 − 候选 / 对照`。同时列出最大值、样本数和失败数。异常慢值不剔除。环境污染须说明证据并整组重跑，正常超线记为未通过。
- 300 ms 是阻塞实验的交互上限，常规保存仍沿用更严格的 G2。持锁下降 50%、200 ms 上限、含防抖 800 ms 等为 R19 建议门槛，不能当作已有实测。不得靠减少校验、延长防抖或隐藏重试次数达标。

### 6.3 执行与复核入口

以下命令只供批准实施后在独立副本使用。实际执行以六组按文件互斥的 pytest 分组和 JUnit 汇总覆盖相同用例。复现应检出候选源码提交以确保测量元数据匹配。每次使用全新私有 `HOME`、已激活的对应虚拟环境和共同的绝对证据目录 `RUN`。确认应用实际导入路径。全量测试屏蔽真实网络与模型凭据，保留测试自带模拟传输。避免全局离线开关误拦模拟模型测试。

```sh
# 候选副本
export R19_EVIDENCE="$RUN/concurrency"
export R19_RUN_ID=$(python -c 'import uuid; print(uuid.uuid4().hex)')
env -u QUANTPACT_OFFLINE -u QUANTPACT_LLM_CONFIG -u TUSHARE_TOKEN -u OPENAI_API_KEY -u DEEPSEEK_API_KEY -u DASHSCOPE_API_KEY LITELLM_LOCAL_MODEL_COST_MAP=True LITELLM_OFFLINE_MODE=true python -m pytest -q tests --junitxml="$RUN/pytest.xml"
node --test tests/*.test.mjs
python tools/check_imports.py > "$RUN/imports.json"

# 对照副本执行第一行，候选副本执行第二行。输出子目录均须尚不存在
python tools/replay_r17.py --output "$RUN/replay-r18"
python tools/replay_r17.py --output "$RUN/replay-r19" --compare "$RUN/replay-r18"

# R19_TOOL 指向候选中同一份测量脚本。两行分别在对照和候选副本执行
PYTHONPATH="$PWD/src" python "$R19_TOOL" measure --output "$RUN/locks-r18"
PYTHONPATH="$PWD/src" python "$R19_TOOL" measure --output "$RUN/locks-r19"
python "$R19_TOOL" verify --runs "$RUN"
```

### 6.4 联合交付和回退

- [x] 生成 `docs/phase-acceptance-r19.md`，逐条列出 A1 至 C2、G1 至 G8 的目标、实测、结论、证据位置、失败与修正记录。附三种顺序的关键时间线，即编辑与旧采集、保存与导出、换批与导出。
- [x] 更新 `docs/research.md` 和 `docs/STATUS.md`，说明历史待核怎么处理、什么时候可重新更新、如何找回文字、为何需要重新预览。列出实际修改文件、数据兼容性与回退演练结果。提交 `QP-114 record R19 joint verification`。验收后的纯文档提交须比对候选源码、测试和工具摘要，证明确无运行改动。
- [x] 在隔离副本以 R18 读取 R19 生成的正常和待核样本，验证可展示已有稿件与行情。旧程序不执行新缺日保护，切回旧版前须保全新增工作并暂停相关自动写入。若数据无法无损兼容，报告阻断和可逆迁移方案。禁止用旧快照覆盖新增工作。
- [x] 三条主线全部完成后只提交一份联合评审结论。任一项未通过或待验，列出复现方法、影响范围与剩余工作，正式 R18 继续运行。若全通过，提交用户验收，等待后续固化指令。

**证据边界**　合成输入可验证数据约束、并发顺序、文件恢复及本机耗时。不能据此推断真实缺日概率、真实网络速度、账户配额或独立介质恢复能力。真实使用频率可沿用现有观测安排，不作为本次技术验收的替代条件。
