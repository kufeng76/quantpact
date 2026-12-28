# 第十六轮 · QuantPact 收盘更新、草稿保存与历史修订实施计划

> **已按确认方案实施。** 见[联合验收记录](../../phase-acceptance-r16.md)。保留原目标和工期估算，实际试用另计。

**目标**　收盘更新时可以继续写稿，停笔后尽快明确保存结果，旧行情被修订时能找到原依据并重新审校。

**架构**　保留单机工作台和 JSON 文件。采集与发布分开加锁，保存只校验必要条件，预览和导出仍复算。历史回查复用同一次更新，以最新批次文件的原子替换作为唯一生效点。

**技术栈**　Python 3.11+、FastAPI、HTTPX、Decimal、fcntl、Jinja2、原生 JavaScript、pytest、Node、uv 锁定环境。沿用 R15 的 macOS 前台服务和 LaunchAgent。

**设计依据**　[架构评审与离线实测](../../architecture-r15.md#measure) · [R15 手册](../../baseline-r15.md) · [联合验收](../../phase-acceptance-r15.md) · [研究和写作规则](../../research.md) · [上一轮实施计划](2026-12-22-quantpact-round-15.md)。对照提交为 QuantPact `ad07cdf` 和 DatumPact `a0b4696`。

## 一、先看要验收的三个结果

| 优先事项 | R15 已有证据 | R16 建议通过线 | 对作者的意义 |
|---|---|---|---|
| P0-A 更新与写作并发 | 模拟持有市场目录锁，合法保存返回 409，解锁后返回 200 | 模拟采集停在网络阶段时，100 次独立合法保存全部成功，采集未放行前已有落盘结果。发布边界 100 次交错中串批、静默覆盖、错误导出均为 0 | 取数时照常写。发布后旧稿仍能找回，旧页未保存文字仍能复制 |
| P0-B 自动保存提速 | 5,000 只 × 24 期，保存中位 516.8 ms，单独读取及核验 38.4 ms | 相同负载单次保存 P50 ≤ 150 ms、P95 ≤ 250 ms，中位耗时较同机重测下降 ≥ 60%。正常保存调用全量分析 0 次 | 保留 600 ms 停输等待，建议浏览器端停笔到“已保存”P95 ≤ 1 秒 |
| P0-C 历史修订可见 | 已有完整批次时重取最近两期，更早日期即使上游已改也可能沿用旧值 | 最近两期照常重取，建议每天最多另查 4 个历史日期。固定 24 期、全部响应有效时，6 轮内覆盖其余 22 期。注入的价格、成交额和成员变化全部识别，纯格式变化误报 0 | 能看到哪天重查过、哪天变了、哪些旧结论需要复核，能恢复原证据 |

**建议投入 9 个工程人日。** QP-86 基准 0.5 日 → QP-87 保存 1 日 → QP-88 采集与发布 1.5 日 → QP-89 编辑器 1 日 → QP-90 回查 1.5 日 → QP-91 证据与恢复 2 日 → QP-92 联合验收 1.5 日。先缩短保存占锁时间，再改写入顺序，最后接入回查。真实使用观察另计，技术验收和观察结论分开。

### 全局约束

- 只改 QuantPact 日常市场链路及直接相关的备份、测试和文档。保留自选、固定样本、模拟试点、数契六产品和模型传输范围。无需新服务、新数据库、新模型或数契协议改动。
- 保持 R15 的 24 期目标、20 期下限、60 个自然日回扫、参考目录至少 4,000、交集至少 90%、日期不得回退及原有数值口径。观测日不推定为完整交易日。回查限本批次日线，不承诺发现窗外修订或完整复原历史行业、指数及停复牌。
- 同一草稿仍按日期、题型、批次摘要及稿件格式隔离。原 `issue15=true` 与旧格式继续读取，不为性能改动新增稿件版本。任何批次摘要变化都需重新核对，确认不跨批次继承。
- 验收默认使用临时 HOME、模拟行情和隔离服务，禁用模型外呼。真实材料、草稿、密钥、证券明细、可识别的调试快照不入仓。不开启真实回查、不变更正式调度，不向外发布。后续实装各任务独立留存差异和测试记录，遵循本地提交授权范围。

### 统一评审重点

1. 手动和定时同时触发，或采集中关闭自动更新，不能重复请求或把开关改回去。见 QP-88。
2. 文字仍在变化时响应迟到，或服务器已保存但浏览器没收到回执，不能把新输入标为已存。见 QP-89。
3. 同日换批、两页同版本写入、留题改变推荐顺序，不得让旧稿覆盖或让旧审校继续生效。见 QP-87、89。
4. 回查同数换员、跨日期错位、返回空页、分页未完或停机重启，不能把复用写成已核验。见 QP-90。
5. 发布途中进程退出、冻结留题或历史证据损坏，必须能区分生效批次和未生效候选。见 QP-91、92。

---

## 二、架构变更和边界

### 2.1 一次更新与保存怎样交错

```mermaid
sequenceDiagram
    participant J as 定时或手动更新
    participant M as 市场目录与发布锁
    participant U as 编辑器
    participant P as 行情提供方
    J->>J: 取得独立采集锁
    J->>M: 短锁登记任务和基准摘要 A
    J->>P: 取数、回查、构造候选 B
    U->>M: 校验当前 A 和版本 v，写入 A 的草稿
    M-->>U: 已保存到 A，版本 v+1
    P-->>J: 候选数据就绪
    J->>M: 重取发布锁，核对基准仍为 A
    M->>M: 保留证据，原子替换 A 为 B
    M-->>J: 更新状态，释放锁
    U->>M: 旧页携带 A 再次保存或导出
    M-->>U: 批次已变，保留输入并重新核对
```

**准确界定“可继续写”。** 网络阶段不占用发布锁。短暂提交阶段仍要互斥。以操作取得锁后实际核验的摘要为准。先完成的 A 稿永远留在 A 槽位，B 生效后禁止把携带 A 的请求写入 B。作者可在新版显式复制文字，引用改为“需重新引用”。浏览器未保存输入只在当前页面保留，浏览器崩溃后的逐字恢复不在本轮承诺内。

### 2.2 为什么保存可以更轻

今天的 [save](../../../src/quantpact/research.py) 在锁内调用 `context → current → market.analyze`，附带历史成交、留题和选题排序。R15 [草稿写入](../../../src/quantpact/drafts.py) 实际保存原始编辑字段，不使用这些计算出的文章内容。第一版直接复用题型可用条件，不引入共享分析缓存。

| 请求 | 必做 | 允许省略 |
|---|---|---|
| 正常保存 | 页面授权、文件权限与完整摘要、所选日期、格式互斥、题型可用性、编辑字段、版本冲突和文件替换 | 完整事实表、历史排序、模型、图表、成稿与审校计算 |
| 预览 | 从当前批次复算、检查已存版本和编辑内容、事实引用、待核项、审校摘要 | 无新增跳过项 |
| 导出 | 持锁重新预览、核对摘要和三个严格布尔确认，绑定原批次归档 | 不复用浏览器文本或旧预览结论 |

保留两种真实差异。手填数字可以先存，导出前仍须处理。草稿过期时返回冲突副本和版本提示，行情过期时不得向新批次创建冲突副本。若题型轻量判断与完整判断无法证明等价，受影响题型先走旧路径并标记性能未通过。

### 2.3 历史回查的额度和证据

- **策略。** 建议单独设置“历史回查”，新旧安装默认关闭。开启后依附现有市场更新，不新增定时任务。只在最新日已到本次目标日，且候选含复用日期时执行。首装全量取回的日期不重复查。按北京时间每天最多一次回查，最多 4 次额外日线 HTTP 请求，手动、定时、重启共享。正常刷新请求另计。按现行 1.25 秒间隔，相当于增加约 5 秒发起间隔，实际耗时另测。
- **选择。** 仅选当前候选中直接复用的历史日期。上次尝试最久的优先，从未尝试优先，同顺位先取更早日期。本轮历史日期按顺序选取，已入选的日期在同一轮不重复。每次尝试后移到队尾，失败日期保留上次成功时间。固定窗口内 `ceil(22/4)=6` 轮为全成功时的上界。滚动窗口、暂停、休市、失败或上游延迟按实际覆盖披露。六轮不等于六个自然日，也不保证修订发生后立刻发现。
- **约束。** 先在状态文件登记当日预算已占用，再发额外请求。异常退出宁可少查，不在同日自动补发。沿用限速，回查每日期最多一页、禁重试。出现分页未完只标未完成，不接受截断结果。正常市场分页机制保持原样。
- **资料。** 最新批次包含逐日内容摘要、来源方式、最后尝试与最后成功时间、回查结果及本次变更摘要。旧批次无记录按“上次核验时间未知”处理。新旧批次摘要包含各自完整载荷。额外的日线内容摘要只回答内容有无变化，不能替代批次摘要或恢复旧审校。
- **失败。** 主采集或核心校验失败沿用旧批次。额外回查的空值、超时、错期、重复、覆盖不足或分页未完成，保留该日原值并显式标为“回查未完成”，不计成功。其余合格日可随新行情发布，展示未核验日期。窗口内有回查失败时，在预览和私人稿数据范围中保留同一提示。下一次成功复查该日才解除，滚出窗口另记。若已确认内容有变但原证据无法保存，整次发布中止。

### 2.4 文件分工

路径以 `src/quantpact/` 为起点，测试、工具及文档以仓库根目录为起点。新增文件均为计划项。

| 所属任务 | 拟新增 | 拟修改 |
|---|---|---|
| QP-86 | `tools/benchmark_research.py`、`tests/test_research_benchmark.py` | 无 |
| QP-87 | `tests/test_save_scope.py` | `research.py`、`drafts.py`，保留现有写入函数 |
| QP-88 | `market_refresh.py`、`tests/test_market_refresh.py` | `market.py`、`research.py`、`tests/test_research.py` |
| QP-89 | `tests/save-state.test.mjs` | `static/research.js`、`static/review.mjs`、`templates/research.html`、`tests/test_research_drafts.py` |
| QP-90 | `market_recheck.py`、`tests/test_market_recheck.py` | `market.py`、`market_refresh.py`、`providers/pro.py`、`research.py`、`templates/research.html`、`static/research.js` |
| QP-91 | `market_revisions.py`、`tests/test_market_revisions.py` | `market.py`、`market_refresh.py`、`followup.py`、`research.py`、`templates/research.html`、`tools/local_snapshot.py`、`tests/test_local_snapshot.py`、`.gitignore` |
| QP-92 | `tests/test_research_concurrency.py`、`docs/phase-acceptance-r16.md` | `docs/research.md`、`docs/STATUS.md`、`docs/roadmap.md` |

## 三、实施任务与逐项验收

每项先运行所列新增用例，记录预期失败，再实施并重跑。通过后保存独立差异、命令、结果和回退点。不能以删断言、改变旧样本或隐藏失败的方式过关。

### Task 86: QP-86 · 固定可比较的基线 · 0.5 日

- [x] 在 `tests/test_research_benchmark.py` 写 `test_repeatable_fixture`、`test_reject_failed_sample`。断言 `(len(days), sum(map(len,days.values()))) == (24,120000)`，两次独立生成的批次摘要相同。注入 409、错误版本、漏记录或少一次采样时工具非零退出。运行 `uv run --locked pytest -q tests/test_research_benchmark.py`，先确认基准工具尚缺。
- [x] 将[架构文档计时脚本](../../architecture-r15.md#verify)提取为 `build_batch(root: Path) -> dict` 和 `run_benchmark(root: Path, warmup: int, runs: int) -> dict`。沿用固定日期、代码、价格和成交额公式，计时从发出请求到完整响应返回。每次修改等长文字，校验版本和落盘内容。单列 load、analyze、首页、保存、预览和导出，导出在临时目录，确认不含模型与外部请求。耗时用单调时钟，P95 取升序第 `ceil(0.95*n)` 项。
- [x] 在尚未修改业务代码的 R15 上运行 `uv run --locked python tools/benchmark_research.py --warmup 5 --runs 100 --output var/r16/before.json`。默认执行第四节 B1 的两组，每组各操作预热 5 次，正式保存 100 次，其他操作各 20 次。保留逐次计时、样本摘要、机器与依赖版本、应用提交和工作区差异摘要。重跑本节测试并冻结结果，后续对照不得覆盖。

### Task 87: QP-87 · 保存仅校验写入条件 · 1 日

- [x] 新增 `test_save_without_analysis`，以 [现有 setup](../../../tests/test_research_drafts.py) 取得页面后再监测 `market.analyze`、`followup.tracked` 和 `rank_updates`。断言 `(response.status_code, version, analyze_calls, tracked_calls, rank_calls) == (200,1,0,0,0)`。运行 `uv run --locked pytest -q tests/test_save_scope.py`，规划期已在 R15 临时批次独立运行下列用例，保存返回 200，三个调用次数实测为 (1, 1, 1)，末行断言按预期失败。

```python
from unittest.mock import patch
from test_research_drafts import setup
from quantpact import market, research, followup

def test_save_without_analysis(tmp_path):
    client, request, _ = setup(tmp_path)
    with (patch.object(market, "analyze", wraps=market.analyze) as analyze,
          patch.object(followup, "tracked", wraps=followup.tracked) as tracked,
          patch.object(research, "rank_updates", wraps=research.rank_updates) as rank):
        result = client.post("/api/market/save", json=dict(request, issue15=True))
    assert (result.status_code, result.json()["version"]) == (200, 1)
    assert (analyze.call_count, tracked.call_count, rank.call_count) == (0, 0, 0)
```

- [x] 在 `drafts.py` 增加 `eligible_topics(data: dict, day: str, *, issue15: bool) -> frozenset[str]`。只用截至所选日期的数据。板块题要求当日按 `market.board` 至少两类。续涨与成交题要求末两期成员交集非空。历史分组题还要求 R15 格式、七期完整且七期交集非空。复用现有集合与日期函数，不重新计算金额、排名或组内信号。
- [x] 在 `research.py` 抽出 `checked_batch(body: dict) -> dict`，供 `current` 和 `save` 共用。仅 R15 正常保存走轻量判断，保留旧格式的原路径。仅在批次摘要仍一致时复用本进程已验证的结构检查结果，不缓存请求字典、留题、排序或审校状态。持市场锁重新读盘校验摘要，验证格式、题型、字段及版本，调用原 `drafts.save`。不信任前端可选题列表。遇到缺字段、非法价格、成交额越界等异常结构时拒绝写入。对无法快速确认的批次回退完整校验。
- [x] 新增 `test_eligibility_parity`，对 1、2、6、7、20、24 期，单板块、交集为空、缺期、零成交额和正常样本逐日逐题，与原完整 `context` 的准入结果对照。至少 100 组确定性生成样本，差异 0。另测旧格式与 R15 混用、错摘要、文件损坏、超长输入、题型类型错、相同版本双写。每个拒绝用例检查目标文件内容和版本。
- [x] 运行 `uv run --locked pytest -q tests/test_save_scope.py tests/test_research_drafts.py tests/test_history_editor.py tests/test_cross_editor.py tests/test_lead_editor.py tests/test_series_editor.py`。预览和导出各自仍调用全量分析。预览后再改文字、版本、批次或取消任一确认，旧请求均不能导出。

### Task 88: QP-88 · 分离采集锁和发布锁 · 1.5 日

- [x] 新增 `test_save_while_provider_waits`。以事件屏障暂停模拟行情响应，等待保存完成并读取文件，然后才释放行情响应。断言 `(save.status_code, stored["version"], provider_released) == (200,1,False)`。运行 `uv run --locked pytest -q tests/test_market_refresh.py`，先复现 409。并发顺序用事件控制，超时只用于防挂死。
- [x] 新增 `market_refresh.py`。提供 `collection_lock(root: Path)` 上下文管理器，复用 `refresh_lock(root / "collector")`。原 `refresh_lock(root)` 继续负责市场状态、留题、保存、发布和导出。唯一双锁顺序为采集锁 → 市场锁。保存和导出不申请采集锁，后台与前台进程使用相同锁文件。
- [x] 保持 `market.update(root=ROOT, *, scheduled=False, now=None)` 调用签名。先取得采集锁，短持市场锁复核自动开关、时段和当日已到状态，登记 `attempt_id`、`slot`、`base_digest` 和开始时间。首次无批次用空值。定时重复触发跳过，手动重复触发报告“正在采集”。采集中关闭开关只影响下次，结束时合并最新开关值。
- [x] 释放市场锁后再查证券目录、日线、指数、行业和涨跌停，计算摘要并把候选写到同文件系统的私有临时文件。最终取市场锁，重新验证旧摘要和任务编号，复读最新状态，保留提交前已有的留题结果，原子替换 `latest.json`，最后写状态。若旧摘要改变，放弃候选。若竞争，采集方按 50 ms 间隔最多等 2 秒，超时放弃发布，不能覆盖正在写入的文件。不得在市场锁内等待网络或退避。
- [x] 保留 `market.publish(root, data)` 供现有测试与离线工具直接调用。拆出内部已持锁提交函数，禁止在持锁时二次申请相同文件锁。为存储忙使用独立可识别异常，不能把所有 `ProviderError` 当成可重试锁竞争。校验失败与上游失败保留上一次成功批次。
- [x] 新增 `test_two_process_one_capture`、`test_switch_survives_completion`、`test_base_changed`、`test_pin_during_capture`、`test_abandoned_attempt`。跨进程手动和定时同时到达，模拟上游只执行一条采集链。进程中止后由下一持锁者核对磁盘实际摘要并标记中断或已发布，不能永久显示采集中。运行 `uv run --locked pytest -q tests/test_market_refresh.py tests/test_research.py tests/test_followup.py tests/test_watchlist.py`。

### Task 89: QP-89 · 编辑器明确保存状态与恢复动作 · 1 日

保持现有错误正文的 `detail` 文本，增加稳定的 `code` 字段。浏览器依据代码处理，停止通过消息中是否含“冲突”来决定下一步。

| 响应 | 作者看到什么 | 自动动作 |
|---|---|---|
| 200 | 已保存、版本和时间 | 只允许匹配当前编辑序号的回执清除未保存标记 |
| 409 `MARKET_BUSY` | 正在提交行情，文字已保留 | 仅对明确未写入的保存，依次等待 150、350、700 ms，最多再试 3 次。失败后保留手动重试 |
| 409 `BATCH_CHANGED` | 行情已更新，当前文字尚未写入新版 | 停止重试，撤销预览和确认，保留输入，提供复制文字及重新核对入口 |
| 409 `DRAFT_CONFLICT` | 另一页面已保存，本次已另存冲突副本 | 不自动覆盖。可看当前稿、冲突副本并手动恢复 |
| 409 `SAVE_UNCONFIRMED` 或请求中断 | 保存结果未确认 | 不盲重放。先读回当前版本及字段，完全匹配才确认，否则保留本页并提示核对 |
| 403、422、完整性异常 | 页面失效、字段错误或批次异常的具体原因 | 不自动重试或刷新，保留文字。只有服务器确认冲突副本写入后才显示已另存 |

- [x] 新增 `tests/save-state.test.mjs`。用可控 Promise 和虚拟时钟断言 `busy → busy → ok` 共发 3 次，持续忙最多 4 次，过期和冲突各只发 1 次。旧回执不得清除较新输入。运行 `node --test tests/save-state.test.mjs`，先确认缺少处理逻辑。
- [x] 在 `research.py` 返回上述错误代码，在 `static/review.mjs` 提供 `retryDelay(code, retries) -> number | null` 和 `sameSavedEdit(sent, current) -> boolean`。读回确认要求相同批次、日期、题型、格式、全部规范化编辑字段及 `sent.version + 1`。读回失败仍标未确认。保留 `singleWriter`、600 ms 防抖及已有离页保护。
- [x] 修改 `static/research.js` 与模板。重试前核对页面、题型和编辑序号，期间有新编辑时仅提交最新输入。保存未确认不得自动切页或导出。遇过期禁止静默迁移，复制沿用 `copyAuthor` 并替换旧引用。即使剪贴板不可用也能选中文字。前端静态资源版本随本轮更新，草稿格式不变。
- [x] 运行 `node --test tests/*.test.mjs` 和 `uv run --locked pytest -q tests/test_research_drafts.py tests/test_market_refresh.py`。两标签页从相同版本同时写不同文字，最终一个新版本、一个可恢复冲突副本。另模拟服务端已写入但响应丢失，读回匹配时不新增版本或冲突文件。

### Task 90: QP-90 · 受限的历史回查与修订判定 · 1.5 日

- [x] 新增 `test_six_round_rotation`、`test_revision_at_3_7_20`。固定 24 期，从新到旧编号。第 3 期改收盘使一只由涨变跌，第 7 期改变成交额，第 20 期替换一只证券但总数不变。运行 `uv run --locked pytest -q tests/test_market_recheck.py`，在旧实现在用缓存时证明三处修订均未被读到。
- [x] 在 `market_recheck.py` 定义 `select_dates(reused: set[str], audit: dict, limit: int = 4) -> list[str]` 与 `day_digest(rows: dict) -> str`。选择顺序按第二节。按代码排序并规范化收盘、昨收、成交额再摘要，使用精确十进制表示，禁止经浮点转换。纯格式差异沿用原行表示，避免旧留题按字面比对时误报。增删成员和同数换员都必须可见。
- [x] 在 `providers/pro.py` 新增受限单页方法 `daily_page(day: str) -> list[dict]`，复用字段、主键、类型、分页标志和限速校验。仅允许市场回查客户端使用，每次最多一个 HTTP 请求。明确还有下一页或满页且无法判断是否完整时拒绝。原有核心采集、试点和自选的分页规则及计数器不受额外回查影响。
- [x] 在 `market.capture` 标明正常取回与复用的日期，保持老调用方式。在 `market.update` 主采集通过后追加回查阶段。沿用日线校验、原参考目录和同一限速节奏。只对新旧共同日期做内容差异判定，包含正常重取的最近两期。新增日期、滚出、窗口内空日补回分别记录，不当成价格修订。正常重取时已有观测日突然变空，阻止主批次替换。额外回查变空时按第二节保留旧值并告警。
- [x] 在 `/api/market/schedule` 增加可选布尔字段 `recheck`，省略时保留原值。页面明确说明最大额外请求数。状态记录 `recheck_budget_day` 和当日已预留上限，按北京时间落盘并在同日重启后沿用。关闭再开启不重置当日预算。批次内 `day_audit[日期]` 存 `content_digest, source, last_attempt, last_verified, outcome`。来源区分正常抓取、历史回查和历史复用。无记录时显示未知，暂时复用不能刷新成功时间。
- [x] 新增 `test_budget_and_restart`、`test_partial_or_invalid`、`test_numeric_equivalence`、`test_rolling_and_skips`。断言用模拟时钟推进六个各自满足预算条件的日期，独立测试同一冻结窗口的选择器。六轮回查并集为 22 个日期，首次完整覆盖前无重复。单日连点、定时重复、重启合计额外请求 ≤ 4。关闭、首采无复用、当日日线尚未到时均为 0。输入行乱序、`10.0` 与 `10.00` 无误报。重复行、空页、错期、交集不足、超时和截断不改原值、不更新最后成功时间、未验标记不消失。
- [x] 运行 `uv run --locked pytest -q tests/test_market_recheck.py tests/test_provider.py tests/test_research.py tests/test_market_refresh.py`。对照按修订后完整输入独立生成的期望值，核对上涨数、成交额差、成员差异、MA20 合格数和七期共同样本。校验回查不会改动自选状态或消耗自选的调度时段。

### Task 91: QP-91 · 证据留存、影响提示与可恢复性 · 2 日

**规划时新增的实证。** 在临时目录使用 [合成批次](../../../tests/test_research.py) 留下续涨问题，下一次发布触发 [preserve_results](../../../src/quantpact/followup.py) 写 `followups/<id>.result`。此时 [备份清单函数](../../../tools/local_snapshot.py) 拒绝整个目录，报“发现范围外文件”。这个实验没有读取真实工作目录。保留历史修订依据前先修复此处兼容性，不放宽到任意扩展名。

- [x] 先为 `tests/test_local_snapshot.py` 加 `test_frozen_result_round_trip`。使用真实留题函数生成文件，跑 `uv run --locked pytest -q tests/test_local_snapshot.py` 确认上述失败。仅允许 `market/followups/<64位小写十六进制>.result`，核对同名留题、内部 id 和 checksum。错误位置、异常名称、符号链接、损坏结果均拒绝。恢复时再次核对，采集子目录中的 `.refresh.lock` 继续忽略。
- [x] 新增 `tests/test_market_revisions.py`，用 A → B → C 两次发布覆盖普通滚动与历史变更。断言 `original_bytes == restored_bytes`，变更来源可追溯，旧稿从旧依据复算，旧审校不能用于 B 或 C。先跑 `uv run --locked pytest -q tests/test_market_revisions.py`，确认缺失历史修订凭据。
- [x] 在 `market_revisions.py` 实现 `diff_days(before: dict, after: dict) -> dict`，按日期记录新增、滚出、补回、变更分类、前后日摘要、成员新增移除数及字段变化数量。页面和日志只显示汇总。相同日线仅采集时间变化时不提示价格修订。保留 R15 批次摘要规则，仍按新批次处理。
- [x] 实现 `retain_pair(root: Path, before: dict, after: dict) -> None`。仅在确认日线修订或窗口内补回时，将核验后的前后批次各按摘要保留在 `market/revisions/<digest>.json`，可用硬链接去重，已有文件需复核。候选内嵌前批次摘要、日期差异和上次生效修订批次引用，普通批次直接引用最近已生效的修订批次，下一次修订再从此处向前串联。只从当前已发布批次沿引用读取修订记录，避免把未发布残留文件展示为生效事件。目录 0700、文件 0600，补充忽略目录规则。首轮只统计占用，不自动删除依据。
- [x] 发布锁内先复核基准，调用 `preserve_results`，确认旧稿及留题可保留，必要时留存前后依据，再原子替换。把需要预处理的大文件校验和写入移至锁外，锁内核对候选身份。替换前失败保留 A，替换后状态写失败以实际 B 为准，下次恢复仅修复状态。将新增的修订目录列入版本控制忽略规则。所有被中断的暂存文件均需能识别并安全清理，不能妨碍随后的离线备份。
- [x] 在研究页显示最近修订日期、变更字段和数量、已核与未核日期。提示旧批次的草稿和归档需重新核对，按原批次及日期标记“可能受影响”，不得声称每篇结论都已改变。锚点、原七期名单、原间隔或首个后续观测日变化时留题进入 `review`，不悄悄重判。无关日期的改动不应导致所有留题失效。未完成回查提示必须进入预览和导出的同一文本及审校摘要。
- [x] 运行 `uv run --locked pytest -q tests/test_market_revisions.py tests/test_followup.py tests/test_history_editor.py tests/test_local_snapshot.py tests/test_research_drafts.py`。注入磁盘写失败、切换前退出、切换后退出、证据缺失和摘要损坏。验证原文、归档和冻结结果未被覆盖，真实恢复操作只生成隔离副本。损坏时标“依据不可用”，不得显示已复核。

### Task 92: QP-92 · 组合场景与放行 · 1.5 日

- [x] 在 `tests/test_research_concurrency.py` 建立跨进程事件屏障。先在 R15 对照副本复现保存被锁拒绝，再在候选版本运行 `uv run --locked pytest -q tests/test_research_concurrency.py`。交错顺序和断言见下表。失败时回到所属任务修改，禁止放宽目标后沿用旧测量。
- [x] 用 QP-86 同一工具、同一输入和同一台机器测 `--output var/r16/after.json`。记录样本校验、耗时、锁持有区间、错误类型、上游额外请求和保存版本。性能异常重复整轮并保留原记录。不得剔除失败请求后宣称达标。
- [x] 用隔离 HOME 启动测试服务，浏览器测试 320、768、1440 像素下的自动保存、两页冲突、旧页保留、历史复制、重引、重新确认与下载。分别用续涨、板块、成交结构、上涨次数四题。对照下载和归档的字节，核对预览文本及依据。
- [x] 运行 `uv run --locked pytest -q`、`node --test tests/*.test.mjs`、`uv run --locked quantpact verify --sample daily --day 2026-12-16` 和 `uv run --locked quantpact verify --sample fault --day 2026-12-11`。旧 425 项 Python、9 项前端用例逐项保留通过，新增全部通过。合成正常日六项为 `[5,2,2,1,4,2]`，故障日双协议同状态且无业务数值。
- [x] 在 `docs/phase-acceptance-r16.md` 逐项填入对照版本、基线、实测、通过或失败、复现命令与未测项。更新手册、交付记录和路线图。不得以自动化通过代替实际用户观察。

## 四、联合验收清单

| 编号 | 操作与样本量 | 通过标准 |
|---|---|---|
| A1 网络阶段 | 让模拟提供方等待，4 题各连续递增版本保存 25 次，保存完成前不放行 | 全部 100 次成功且文件内容正确。采集任务自身在持有发布锁时发起的上游请求数为 0，等待网络的时间为 0，保存 P95 ≤ 300 ms |
| A2 发布边界 | 保存先完成、发布先完成各 50 次。另暂停在发布临界区测试忙重试 | A 先存只改 A。B 先发布则 A 请求明确拒绝。临界区忙可恢复，延迟重试不跨批。旧页无法直接导出 |
| A3 重入和异常 | 手动与定时并发、采集中暂停、强制退出、恢复重跑，四类各 10 次 | 每次至多一个采集者，暂停不反弹，下一合法时段可运行，不留下永久“正在采集” |
| B1 服务端 | 同机各 100 次保存，其他操作各 20 次。无留题与含已冻结留题两组分别报告 | 标准无留题组达到第一节绝对及相对目标。有留题组保存 P95 ≤ 250 ms。首页、预览、导出中位耗时较各自对照回退 ≤ 10% |
| B2 浏览器 | 普通编辑 40 次，四题各 10 次。从最后一次输入到确认，含 600 ms 防抖，记录失败与重试 | P95 ≤ 1 秒，无误报已保存。另测连续输入、切题和响应丢失，最后一次输入与恢复结果一致或明确显示未确认 |
| B3 审校保护 | 四题各测改字、换题或换组、换批、旧版本、待核数字及取消确认 | 所有失效场景拒绝旧审校。有效稿与原版同输入、同口径下事实和引用一致，新增回查提示单列比较 |
| C1 回查 | 开关关闭、首次采集、固定 24 期六轮、窗口逐日滚动、模拟同日重启 | 请求数严格符合预算，固定窗口完整覆盖 22 期，滚动只展示实际覆盖。回查结果与合成提供方独立答案一致 |
| C2 证据 | 注入第 3、7、20 期修订，另测同数换员、短页错误、空页、格式变化与中间补日 | 有效修订全部发现，无效响应 0 次替换，纯格式误报 0。相关留题转复核，未受影响题仍按原依据处理 |
| C3 恢复 | 含已导出稿、冲突稿、四类留题、冻结结果和修订前后批次的隔离目录，完整备份再恢复 | 清单与逐文件内容一致，原稿及修订后指标都可复算。篡改任一受检证据后拒绝通过，不覆盖当前工作目录 |

**取样规则。** B1 两组都在基线与候选各跑一遍。第二组在同一合成批次副本上，用倒数第二期作为锚点，分别留续涨、成交尾部、上涨次数中档三题，执行冻结并断言有 3 个结果。规划期已用临时样本验证这三题均能冻结。该样本没有符合成交交叉留题条件的组，不能强造第四题。C3 另用 [成交交叉夹具](../../../tests/test_cross_editor.py) 补齐第四类并同目录备份。报告中位数和 P95，浏览器记录真实 UI 事件，网络阻塞试验单列。若计时噪声导致指标越线，记录原因，重新完整对照，保留每次结果。

**放行规则。** A、B、C 全部通过后才建议标记 R16 技术验收通过。出现静默丢稿、错误批次写入、失效审校仍可导出、已知修订丢失、恢复不一致或超过请求预算，立即停用受影响写入或回查，保留现场并回退。只有性能未达标时保留功能验证结论，明确标为性能未通过。

## 五、灰度、回退与观察

1. **先隔离。** 用合成材料完成上述联合验收。进入个人试用前按 R15 停写流程留存数据和两仓版本。若旧工具因已有 `.result` 拒绝备份，使用已通过 QP-91 的兼容工具完成校验及隔离恢复，再切换。不得删除留题来通过备份。
2. **分步启用。** 首先使用保存与锁改动，历史额外请求保持关闭。确认当前账户额度后再主动开启历史回查。验收报告分别记录额外请求数、最新截止日、回查日期、失败原因与写作体验。服务与定时任务使用同一份代码，不能混跑 R15 与 R16 写入器。
3. **按故障回退。** 回查异常先关闭额外请求，保留已写证据。保存优化异常可恢复完整 `context` 校验。发布一致性异常则暂停调度并停止写入，先保全最新草稿和归档，在隔离目录复核旧版与回退前快照。旧版不认识的新证据留在原副本，禁止把旧备份直接覆盖新稿或让旧程序继续改写新格式资料。
4. **观察十个新观测日。** 本机只记保存耗时与状态计数、更新截止日、历史回查成功率和额外请求、发现修订次数及人工恢复次数。若未遇真实修订，记录“未观察到”，以注入试验说明检测能力。该阶段不纳入 9 个工程人日。
