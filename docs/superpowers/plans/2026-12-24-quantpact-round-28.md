# 第二十八轮 · QuantPact 智能投研插件研发计划

> **执行说明**　2026-12-24 启动。开发分支 `codex/round-28`，依照 [AGENTS.md](../../../AGENTS.md) 隔离研发。按任务勾选，已实现、技术验收和用户验收分别记录。当前进度见[研发记录](../../phase-acceptance-r28.md)。

**目标**　在 DSH 完成标准复盘、自主研究、假设验证和报告输出四项业务任务，保留可复算依据。

**架构**　复用现有 Python 金融计算，先交付独立只读接口，再以 MCP 适配 DSH。研究程序在 Docker 处理许可快照，预算和输出检查由容器外的控制器负责。

**技术栈**　Python ≥ 3.11、uv、Decimal、Pydantic、pytest、Node、MCP stdio、Cordis、Docker Python 3.13。

**设计依据**　[R28 技术方案](../../architecture-r28.md) · [R27 对照](../../ux-review-r27.md)

## 全局约束

- 正式分支 `codex/qp-01-02`，起点 `7c86fe4f7a5df65a7502e39c1ec12e30081d2a27`。启动命令为正式仓库的 `python3 tools/dev_copies.py create round-28`，已创建的轮次直接续用。
- 仅在 `~/code/quantpact-dev/round-28/quantpact/` 开发。相邻 `quantpact-control/` 固定对照提交。各自使用独立环境、临时 HOME、TMPDIR、空凭据后端和合成数据。禁止将正式数据、凭据、备份或稿件移入副本。不得切换正式工作台或调度。
- 每项先写失败用例，确认失败原因，完成最小实现并运行定向测试。阶段结束执行整套回归、记录偏差、提交开发仓库。下列路径相对开发仓库，Python 模块路径相对 `src/quantpact/`。
- A → B → C → D → E。A 至 D 已完成隔离技术验收。E 首轮未通过，整改后第二轮独立评测及交付技术审查通过，待正式环境用户验收。每段均保留前一段可用能力，尚未实现的工具不注册。
- 逐股快照按许可筛选，模型只接收许可汇总。Docker 不可用时拒绝自编程序。每次研究最多 10 次、累计 300 秒，单次至多 60 秒。

## 评审重点

| 风险 | 预期行为 | 覆盖任务 |
|---|---|---|
| 同日重采或执行中换批 | 返回 BATCH_CHANGED，禁止混用 | 02、03 |
| 运行状态遗留或初次空库 | 查询不写状态、不建锁、不补数据 | 01、02 |
| 同量换股、并列、无后续期 | 明示共同样本，按并列取全，后续分母独立 | 04、13 |
| 并行重试、取消、重启 | 预算不会重置，孤儿容器可清理 | 11、12、14 |
| 宿主终端、日志、产物或草稿泄露数据 | 测试有效权限和实际模型输入，拒绝越界输出 | 10、12、17、18 |

## A · 独立只读研究接口

- [x] **R28-01 依赖和只读边界。** 检查 market_store、market_refresh、market_revisions、facts、turnover、followup。将读取路径与写入风险列入研发记录。用空目录与遗留 running 状态验证无目录创建、恢复、联网和取凭据。
- [x] **R28-02 独立接口。** 新建 `research_api.py`，提供 `get_data_status(root: Path) -> dict` 和 `query(root: Path, tool: str, *, as_of: str, batch_digest: str) -> dict`。root 只允许应用注入。以显式白名单接入五项查询。先在 `tests/test_research_api.py` 断言涨跌平、分母、MA20、成交尾部、板块和留题结果。不得依赖 Web 路由或模型。
- [x] **R28-03 批次和证据。** 在同一模块定义 ResearchError.code 和 v1 返回结构。测试空库、非观测日、损坏、换批、修订依据缺失、历史截断、JSON 精度和成员隐藏。对状态和查询分别做真实文件前后对照。
- [x] **R28-04 双副本核对。** 新建 `tools/compare_r28.py`，在各自解释器用同一合成生成器构造 5,000 只 × 24 期，分别读取原始 R27 计算和新接口。比较所有日期的核心值、证据、回访及首期降级。对照仓库仅输入脚本，不修改其源码。结果不一致时逐字段定位。

验证命令在各自副本的隔离环境内执行，脚本结果只含合成汇总。预期定向测试全通过，两份 JSON 字节一致。

```sh
set -e
export PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
export HOME="$PWD/var/home" TMPDIR="$PWD/var/tmp" PATH="$PWD/.venv/bin:$PATH"
python -m pytest -q tests/test_research_api.py
python - candidate < tools/compare_r28.py > var/candidate.json
(
  cd ../quantpact-control
  export HOME="$PWD/var/home" TMPDIR="$PWD/var/tmp" PATH="$PWD/.venv/bin:$PATH"
  python - reference < ../quantpact/tools/compare_r28.py > var/reference.json
)
cmp var/candidate.json ../quantpact-control/var/reference.json
```

## B · MCP 与宿主

- [x] **R28-05 协议启动。** 修改 `cli.py`、`pyproject.toml`、`uv.lock`，新增 `mcp_server.py`。用 `tests/test_mcp_server.py` 先测试空库探测、初始化、tools/list、退出与重连。实现 `quantpact mcp`，无 SDK 环境仍能运行旧命令。
- [x] **R28-06 六个只读工具。** 新增 `mcp_tools.py`。定义严格参数模型，禁止路径、额外键和隐式日期替换。用真实 stdio 客户端逐个比对 A 的结果、错误码、批次和日志。验证不依赖 8788。
- [x] **R28-07 插件安装。** 按方案第二节添加插件目录、manifest、patch、图标、中文说明和稳定启动路径。通过 `tests/test_dsh_bundle.py` 检查打包结果。在独立 DSH profile 试装、停用、重启、卸载，检查工具重复和残留进程。
- [x] **R28-08 复盘联调。** 增加 `skills/daily-review/SKILL.md`。用已安装 DSH 及许可合成批次核对工具调用轨迹、缺数提示、日期和范围。真实收盘任务单列，正式数据留在原位。

按[安装与复验](../../dsh-r28.md)安装 mcp 可选依赖并设置 QUANTPACT_DSH_CLI 后，验收用 `python -m pytest -q tests/test_mcp_server.py tests/test_dsh_bundle.py`，另附真实宿主版本、配置范围、工具清单和脱敏复盘记录。协议测试不能代替 DSH 实测。

## C · 数据准备与自主研究

- [x] **R28-09 数据目录。** 在 `research_datasets.py` 实现 describe_dataset，列出方案第四节两张表的范围、缺失、单位、字段和可用期数。拒绝任意表名和未来日期。
- [x] **R28-10 快照。** 实现 prepare_dataset，按截止日和字段筛选，写私有只读快照与清单。验证跨日成员映射、越权字段、符号链接、未知 ID、换批和重读一致性。
- [x] **R28-11 执行镜像。** 新建 `runner/Dockerfile`、独立依赖锁和 `research_runner.py`。先测试无 Docker、无镜像、超时及磁盘上限。固定镜像和挂载，禁用网络和提权，验证退出和取消均回收。
- [x] **R28-12 研究执行。** 在 `research_budget.py` 先实现持久预算，接入 run_research。用受控时钟测试 9→10、299→300、并发占用、超时重试和重启。实测拒绝日志、无效 JSON、原始表和越界文件。
- [x] **R28-13 探索 Skill。** 增加 `skills/exploratory-research/SKILL.md`。用开放题至少五题验证自主编程，首题按技术方案末节独立手算。保留原代码和每次修正的原因。

验收用 `python -m pytest -q tests/test_research_datasets.py tests/test_research_runner.py tests/test_research_budget.py`。单列真实容器结果、峰值资源和残留检查，跳过的集成测试不可计通过。

## D · 研究复核与输出

- [x] **R28-14 记录。** 在 `research_runs.py` 扩充 C 的尝试记录为 ResearchRun，按 run_id 和尝试号分离，验证中断恢复、重复保存、删除临时输出后保留引用仍可读。
- [x] **R28-15 复跑。** 在 `research_verify.py` 实现 verify_research，分别测试篡改代码、结果、环境和快照，按同一预算复跑确定性任务并报告首个差异。
- [x] **R28-16 复核 Skill。** 增加 `skills/research-audit/SKILL.md`。对错误分母、前视、选择偏差、成交与指数贡献混淆、证据不足分别验收。
- [x] **R28-17 报告 Skill。** 增加 `skills/research-report/SKILL.md`。同一任务生成私人报告与公众号初稿，逐项检查引用、授权、私人字段隔离和人工发布边界。

验收用 `python -m pytest -q tests/test_research_runs.py tests/test_research_verify.py`，附同一研究两种输出和独立复跑记录。

## E · 综合验收与交付

**第二轮结论。** 使用者已另行授权。候选 0.1.0-r28.5 完成[第二轮独立评测](../../../evaluations/r28/round2/README.md)，首次 17/20，自主修正后 20/20。10 次额度含 2 次失败、4 次成功原程序和 4 次匹配复跑，未增额。双副本回归及技术交付审查通过，尚未合入。

**首轮记录。** 勾选表示已执行，是否通过另列。[本轮评测](../../../evaluations/r28/README.md)首次 16/20、自查后 18/20。S03 关键错数及复跑覆盖 4/6 分别否决交付。修订版 0.1.0-r28.4 的专项复测不改原分。研究授权已用完，另行评测须由使用者决定。

- [x] **R28-18 回归。** 两副本分别运行下列完整检查，记录依赖、用例增减、金融差异、越权、宿主和容器故障。确认正式业务文件写入次数为 0。
- [x] **R28-19 业务评测，第二轮通过。** 在 `evaluations/r28/` 固定下表 20 题、独立预期、模型版本、首次结果和允许修正后的结果。完整报告失败和样本局限，不能替换失败题。
- [ ] **R28-19 用户验收。** 技术验收通过后，另行由用户在正式使用环境核对四项业务任务。
- [x] **R28-20 交付准备。** 编制安装、升级、卸载、恢复与故障手册。停止本轮任务，提交代码、文档和验收结论，检查两副本状态。
- [ ] **R28-20 正式交付。** 待用户验收决定合入。在原正式分支按 [AGENTS.md](../../../AGENTS.md) 执行 `git merge --ff-only`，核对钩子输出和清理范围。不得提前合入或按前缀删除。

```sh
uv lock --check
uv pip check
python -m pytest -q
node --test tests/*.test.mjs
git diff --check
```

| 题组 | 固定题意，按顺序编号 01–10 |
|---|---|
| 标准 | 日期覆盖、涨跌平、未复权 MA20、指数缺失、交易板块、两期交集、并列剔除、零净额、留题回访、同日换批 |
| 开放 | 放量降宽度、次期回升、共同样本敏感性、量宽同增、上涨占比中位数、板块分化、剔除阈值敏感性、反例搜索、指数贡献证据不足、超窗口请求 |

**计分口径**　20 题逐题记录是否完成、证据是否一致和是否需修正，分别报两组及合计。首次无需修正至少 16/20，预算内自主修正后至少 18/20。开放组单报首次及最终完成率。数据不足题只有明确指出缺口且未编造答案才得分。标准计算一致性、关键数字追溯、确定性复跑、数据不足识别均须 100%。越权、意外写入或关键错数任一发生即不通过，安装生命周期和原 Web 回归必须通过。
