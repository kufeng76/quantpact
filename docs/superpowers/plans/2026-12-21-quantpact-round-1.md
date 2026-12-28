# QuantPact 第一轮协同研发计划 · 20 日复盘的批次与读取成本

> 执行时按 superpowers:executing-plans 逐项核验。选择委派时可用 superpowers:subagent-driven-development。勾选表示已有验收证据。

**目标**　研究者能判断这次刷新是否成功、眼前引用的是哪一批、20 日复盘能否使用。交付一项工作台改进和两份可供数契独立决策的实测记录。

**架构**　保留进程启动时固定的只读快照。应用记录采集尝试和核验结果，数契继续通过六个已有产品交付。用模拟修订和独立的订单对照检验 DP-Q3，单独测量 DP-Q6。

**技术栈**　Python 3.11+、uv、pytest、FastAPI、Jinja2、SQLite、DatumPact Runtime 0.2.0a2、REST/MCP。

**依据**　[战略](../../PRODUCT_STRATEGY.md) · [协作规则](../../datumpact.md) · [试点手册](../../live-pilot.md) · [交付基线](../../STATUS.md) · 数契分计划（同级源码）（历史路径 `datumpact/docs/superpowers/plans/2026-12-21-datumpact-round-1.md`）

## 联合排期

按一名工程师合计 10 个工作日估算。D1 为启动日，真人排期和真实数据等待时间另计。编号为本地计划标识。每日完成一个可核对的结果，两个项目不要求同步发版。

| 工作日 | 责任方与任务 | 当天或阶段末的验收物 |
|---|---|---|
| D1 | 数契维护者 DP-TR1，应用维护者冻结基线 | 新手试用安排、两边源码版本或本地变更摘要、运行环境、合成输入摘要 |
| D2–D4 | QuantPact QP-10 | 刷新记录、三个入口一致的批次提示、失败与恢复测试 |
| D5 | QuantPact QP-11 / DP-Q3 | 原版与修订版的公开字段对照、应用防混批记录 |
| D6 | DatumPact DP-Q3 | 固定产品版本的订单修订对照，区分应用保护与协议保证 |
| D7–D8 | QuantPact QP-12 / DP-Q6 | 固定窗口的逐次测量、调用量和可归因的耗时 |
| D9 | DatumPact DP-TR1 / DP-Q6 | 独立使用观察汇总、门店日报复用评估、候选去向 |
| D10 | 两边维护者 | 分仓回归、两项决策及下轮触发条件。真实试点和真人试用逐项报告实际完成度 |

若仅有一周，先完成 D1–D5 和对应回归，DP-Q3 标为待非金融复验，DP-Q6 顺延。可信缺陷随时优先。

## 全局约束

- 基线为 QP-09 已交付的 MOCK20 离线演练，20 个开市日、120 个计数、双协议共 240 个不同追踪编号，149 项测试通过。同源复算与外部独立对账分别记录。
- 保持本机单用户、已结束自然日、固定身份和隔离目录。默认离线，合成样例和测试使用临时目录。绝不把模拟输入当真实批次，仓库不留真实明细与凭据。
- 沿用六个产品及其授权、校验和追踪。非 OK 无 `data`。本轮不增加批量端点、修改授权模型或实现自动热切换。每项保留独立可评审差异。

## 重点复核

| 风险 | 预期行为与负责项 |
|---|---|
| 刷新中断或核验到最后一天才失败 | QP-10 保留原回执，显示未完成或失败，禁止冒充本次结果 |
| 新回执已写入、旧工作台未重启 | QP-10 展示当前载入批次，提示重启，问答和报告继续绑定旧批次 |
| 两次采集值相同、时间不同 | QP-10 分列采集时间和快照，避免仅用摘要推断最近一次刷新成功 |
| 同日同池同产品版本混入修订值 | QP-11 分别核对原始响应与应用持有的证据 |
| 历史缓存或并发掩盖开销 | QP-12 逐次记录实际调用与墙钟时间，失败样本单列 |

## QP-10 · 刷新状态与报告依据

**D2 · 采集与发布。** 修改 `src/quantpact/cli.py`、`src/quantpact/pilot.py`，新增 `tests/test_refresh.py`。沿用 `collect`、`verify`、`load_pilot`。在各自试点私有目录中将最近一次尝试记入 `refresh.json`，已核验回执仍为 `current.json`。

- [x] 先写 `test_failed_refresh_preserves_receipt`、`test_interrupted_refresh`、`test_retry_same_snapshot`。断言首次失败无回执，已有 A 后在采集、末日 MCP 核对失败时 A 字节不变，重试成功只在全部通过后更新。
- [x] 运行 `uv run --locked pytest -q tests/test_refresh.py`，确认缺少状态记录导致预期失败。
- [x] 增加 `refresh_status(home: Path, loaded: Pilot | None) -> dict`。记录尝试编号、起止时间、阶段、状态、成功回执标识。用临时文件原子替换，禁止记录原始异常、路径、令牌和行情。单目录串行刷新，第二个写入者不得覆盖进行中的结果。中断后允许重试。
- [x] 复跑上述命令。加入旧版没有状态文件、文件损坏、同时刷新、模拟与真实目录互不影响的用例。未知状态不能推断为成功，状态文件不能授权加载任何数据。

**D3–D4 · 看板、投研助手、导出。** 修改 `src/quantpact/web.py`、`chat.py`（同目录）、`templates/daily.html`、`static/assistant.js` 和 `docs/live-pilot.md`。复用同一状态读取函数和当前进程持有的 Pilot。

- [x] 在 `tests/test_pilot.py` 新增 `test_pinned_views_after_refresh`。按无批次 → A 成功 → B 失败 → B 成功但进程仍载入 A → 重启载入 B 逐步访问页面、助手和 Markdown。先执行 `uv run --locked pytest -q tests/test_pilot.py -k pinned_views` 确认缺少提示。
- [x] 三处显示来源、当前采集时间、统计截止日、快照标识和最近刷新状态。失败时明确“本次刷新失败，当前为上次已核验批次”，新批次未载入时提示重启。旧批次只可作为明确标注的历史结果。没有有效批次时保留待接入、导出 409、助手 stop 且无 facts。
- [x] 复跑 `uv run --locked pytest -q tests/test_refresh.py tests/test_pilot.py tests/test_web.py tests/test_assistant.py`。核对三个入口所引数据和摘要一致，旧对话不能跨批次延用。用 320 和 1440 像素宽度检查提示及下载文件。记录失败、恢复和重启结果。

## QP-11 · DP-Q3 公开响应能否证明同批

**输入与产出**　复用 `tests/test_provider.py` 的修订夹具和 `src/quantpact/evidence.py` 的校验路径。增加 `tests/test_batch_evidence.py`，摘要写入 `docs/STATUS.md`。无需修改协议。

- [x] 先运行 `uv run --locked pytest -q tests/test_provider.py::test_simulated_pilot_and_both_protocols`。复核 13 → 12 → 13、双向混批 4/4 被拒、旧上下文 2/2 被阻断。基线异常先排查。
- [x] 在临时双宿主中分别部署 A 与 B，固定日期、池、身份范围、产品版本。用测试观察器在 `validate` 前记录 REST/MCP 公开字段名，与应用随后附加的 `Request.release` 分栏。禁止将追踪编号或产品版本解释为源批次。
- [x] `test_public_vs_local_batch_evidence` 比较 A/A、B/B、A/B、B/A。检查同批正常报告，带正确本地来源的混批全拒。为仅持有公开响应的消费者单列“可证明、不能证明、证据不足”，不得借用本地摘要判定其能力。执行 `uv run --locked pytest -q tests/test_batch_evidence.py tests/test_report.py`，保留双协议结果。
- [x] D5 向数契提供同编号的合成复现条件、公开字段对照和未覆盖范围。若在当前受支持路径能生成混批报告，立即作为正确性缺陷处理。跨宿主实验不得写成真实源并发验证。

## QP-12 · DP-Q6 二十日趋势读取成本

**输入与产出**　扩展 `tools/benchmark.py`，新增 `tests/test_benchmark.py`，汇总写入 `docs/acceptance.md`。沿用 100 只合成证券、250 个交易日和并发上限 3。QP-08 的 120 次查询、3 次中位耗时 2.22 秒仅作历史参照。

- [x] 写 `test_window_accounting` 和 `test_failed_window_excluded_from_success_latency`。用已知请求序列核对 20 日无复用 120 次、向前滚动一个新交易日且前 19 日命中时 6 次、默认五日无复用 30 次。先执行 `uv run --locked pytest -q tests/test_benchmark.py` 确认缺少分组统计。
- [x] 在基准进程记录每次窗口的日期、缓存命中日数、页面请求数、REST 请求数、产品执行数、状态、追踪数、端到端耗时。独立记录 MCP 发现与查询。不能直接观测的服务端分段标为未测。并行调用耗时不能相加当作页面耗时。
- [x] 固定输入与设备，在预热后以终点索引 39、60、81、102、123、144、165、186、207、228 连续跳转，重复 3 轮，每轮起始清空历史。另取连续 30 个滚动窗口，先预载前一窗口。每次核对全窗口日期和计数，记录失败率、成功样本中位数和 P95。单独保留原默认五日 50 次热查询及 P95 小于 2 秒的门槛。
- [x] 复跑单测及 `uv run --locked python tools/benchmark.py --output var/round1-benchmark.json`。用同日重复访问与跨日跳转作对照，报告调用量、耗时和未归因部分。若只证明请求多，继续测量。只有重复开销可定位且非金融场景复现时才提议数契实验。

## 条件任务 · QP-09 真实试点

获得明确的真实接入授权、本机凭据、接口额度及存储使用范围确认后，另排 1–2 个工程日按[手册](../../live-pilot.md)执行。条件未齐时不发请求，不影响 D1–D10。采集通过与独立验收分别判定。

- [ ] PILOT20 沪深各 10 只、120 个自然日、至少 40 个共同开市日。检查真实标记、末 20 日、六项共 120 值与 240 个不同追踪编号。
- [ ] 用外部独立依据抽查至少 5 日，逐日复核名单、交易状态、原始行情和六项结果，覆盖停牌、除权、历史修订及样本不足。未遇事件明确标记未验证。缺依据或差异未解时保留试用标记，只回写汇总。

## D10 联合验收

- [x] 在 QuantPact 执行 `uv sync --locked`、`uv run --locked pytest -q` 和 `uv run --locked python tools/acceptance.py`。保留原有双协议、失败保护与回滚断言，新增测试通过。模型、真实源和真人观察单列。
- [x] 按[协作模板](../../datumpact.md#交付记录模板)回写 DP-Q3、DP-Q6 的版本、证据、开发成本、异常阻断分子分母和独立消费者数。对照数契决定标明采用、补证、暂缓或保留应用路径。无升级时不填虚构收益。
- [x] QP-10 可独立验收。DP-Q1 在正式多用户前重评，DP-Q2、DP-Q4、DP-Q5 维持原触发条件。不得以本轮离线通过宣布真实试点或 v0.2 正式完成。
