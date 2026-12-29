# R28 B–E · DeepSeek Harness 插件安装与复验

**历史手册**　当前桌面版按[双插件规范](dsh-pair.md)安装、验收和回退。下文保留 R28 研究工具、镜像与授权的操作说明。

[交付与恢复](delivery-r28.md) · [第二轮 20 题评测](../evaluations/r28/round2/README.md) · [技术方案](architecture-r28.md) · [阶段记录](phase-acceptance-r28.md) · [研发计划](superpowers/plans/2026-12-24-quantpact-round-28.md)

## 当前范围

适用于本机 DeepSeek Harness 0.3.0-rc.4，提供 daily-review、exploratory-research、research-audit、research-report 四个技能和十一项工具。六项标准查询无需 Web、Docker 或额外 HTTP 服务。自主研究另需本地镜像和用户授权。复核与生成报告时须保持原授权有效。

**数据范围**　服务从进程所属用户的 `~/.local/share/quantpact/market/` 读取已发布批次，插件不接收数据路径。工具结果会进入所选模型的上下文，使用前核对研究数据、个人留题和模型的适用范围。仅本地启动 MCP 无法限制宿主其他工具或模型服务。未确认传输权限时只用合成数据和已批准的本机环境。

**阶段 E 修订。** 候选 0.1.0-r28.5 的模型文本在 analyze_breadth 中分列 ineligible 和 eligible_not_above。前者为指定日实际样本数减合格数，后者为合格但未严格站上数，无合格样本时后者为空。analyze_turnover 的 cash.up、cash.down、cash.flat 表示成交额增加、减少、不变。analyze_boards 只支持比较板块均值与上涨家数占比，不能据此还原个股。structuredContent 与旧版计算一致。自主研究须提前为各原程序留出复跑次数和时间，合并可共用结果的计算。10 次与 300 秒上限保持不变。

**板块解释。** analyze_boards 的模型文本新增 result.comparison。leaders 依次列出等权涨跌幅、上涨家数占比按展示值领先的板块，保留并列。解释分化时只引用 text，再按需要列出表格。两项指标不足以识别上涨者的平均涨幅，也不能归因到个别股票或指数。核对实际答复，宿主生成的文字仍可能偏离工具证据。

## 隔离开发与复验

在开发副本根目录执行。以下测试在临时目录构造合成批次。DSH 测试自动新建临时 HOME 和 profile，使用回环脚本提供方，无需模型账号。不要把个人配置移入副本。

```sh
set -e
uv sync --locked --extra mcp
mkdir -p var/home var/tmp
export HOME="$PWD/var/home" TMPDIR="$PWD/var/tmp" PATH="$PWD/.venv/bin:$PATH"
export PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
export QUANTPACT_DSH_CLI="/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh"
python -m pytest -q tests/test_mcp_server.py tests/test_dsh_bundle.py
```

预期 10 项通过，未配置镜像时另跳过 2 项真实容器协议测试。未指定 QUANTPACT_DSH_CLI 时跳过实际宿主生命周期测试，未安装可选 SDK 时还会跳过部分协议测试。跳过不能作为联调通过。实际宿主测试会通过其自带的包管理器安装本地目录，需允许其正常启动本地进程。

[自动化复验](../tools/dsh_probe.py)在同一个临时 profile 中执行安装、启动、覆盖停用、再次启动、卸载、再次启动。回环提供方只按脚本发出调用，不进行推理。测试检查模型侧工具目录、真实 Skill 加载和六份可解析回执。标准工具的完整数据另由 [stdio 测试](../tests/test_mcp_server.py) 直接与独立 Python 接口对照。

## 安装到指定环境

以下步骤供验收后在稳定安装位置使用。研发时仅对隔离目录和临时 profile 操作。开发副本和里面的环境会在合入后被清理，不能作为长期安装路径。

在持久保留的 QuantPact 源码目录安装依赖并生成一个新的本机插件目录。构建器使用当前 Python 环境相邻的 quantpact 命令和目标目录内的技能绝对路径，不依赖图形应用的 PATH。

```sh
uv sync --locked --extra mcp
.venv/bin/python tools/build_dsh_plugin.py "$HOME/.local/share/quantpact/plugins/dsh-r28"
```

在 DeepSeek Harness 的插件页选择添加本地插件，选中生成的目录。源码的 `plugins/deepseek-harness/quantpact/` 是模板，须先构建。CLI 的 headless profile 也可单独安装，配置不会自动同步到其他 profile。

```sh
DSH="/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh"
"$DSH" plugin --profile headless add "$HOME/.local/share/quantpact/plugins/dsh-r28"
"$DSH" headless --dump-config
```

核对 quantpact-mcp 和 quantpact-skills 各出现一次，重新启动对应宿主会话。使用本地模型时需在该 profile 中另行配置模型，插件不切换提供方、不存模型密钥。包管理器可能链接本地目录，安装后不要移动它。升级用新目录重新生成，移除旧插件后再装新版。每次同步环境都须保留 `--extra mcp`。长期部署可单独维护插件环境，避免普通同步移除可选依赖。

## 对话验收

> 调用 daily-review，用 QuantPact 复盘最新一期合成数据。先核对目标日和实际日，再查看涨跌平、上涨占比、MA20、成交变化、交易板块及我的留题回访。说明指数和样本限制，只引用工具证据。

| 工具 | 输入 | 应检查的内容 |
|---|---|---|
| get_data_status | 空对象 | dates、as_of、覆盖、目标日和完整 batch_digest |
| get_market_overview | as_of、batch_digest | 涨跌平之和、成交额单位、指数与涨跌停价缺失 |
| analyze_breadth | 同上 | 逐日实际分母，ma 使用 eligible 作分母 |
| analyze_turnover | 同上 | 两期交集、方向、各档剔除数和边界并列 |
| analyze_boards | 同上 | 交易板块均值与上涨面，避免解读为行业排名 |
| get_followup_results | 同上 | 仅在要求时回访，区分等待、待核和已解答 |

宿主中的工具名以 `mcp__quantpact__` 为前缀。状态无数据时停止，指定日缺失时指出范围。遇到 BATCH_CHANGED 重新取状态并重做该组，禁止拼批。REVISION_UNAVAILABLE 和 INVALID_DATA 需先检查本机依据。分析接口拒绝额外参数。

**两种结果表示**　MCP 的 structuredContent 保留阶段 A 的全部汇总依据。模型文本为可独立解析的 UTF-8 JSON，最长 7,000 字节。宽度和成交结果保留日期、摘要、范围和复盘所需指标，省去重复元数据。板块用 equal_weight_return_pct 表示等权涨跌幅，advancing_stock_share_pct 表示上涨家数占比。成交每档用 preset_count、actual_removed_count、remaining_count 区分预设、实际剔除和剩余家数。留题过多时按最近优先、整条保留，最多 20 条，omitted 表示省略条数。未能满足长度限制时返回错误，禁止把部分内容当完整证据。需要逐项审校时查看完整结构化结果。不要将模型汇总替代原始依据。

## 停用与回退

插件页面可停用本地插件。临时 CLI 停用可在启动时通过 `--patch` 同时将 quantpact-mcp 和 quantpact-skills 设为 disabled。卸载 headless 插件可执行以下命令。

```sh
"$DSH" plugin --profile headless remove @local/quantpact
"$DSH" headless --dump-config
```

重启会话后确认工具不再出现，退出旧会话并检查无对应子进程。卸载仅移除该 profile 的插件注册，不清理行情、稿件或留题。若需回退，保留原插件目录及配套运行环境，重新安装原目录。原 Web 工作台和调度独立运行。

## 阶段 C · 开启与关闭自主研究

从阶段 C 升级时需重新构建研究镜像和插件，旧镜像缺少版本与种子标记。以下操作在 QuantPact 源码目录进行。要求本机 Docker 的 Linux 容器、可访问的 `/var/run/docker.sock` 和 PATH 中的 docker、uv。实测 Apple Silicon。构建时需要基础镜像和锁定依赖，运行时禁止拉取。预构建只向 Docker 发送 [入口程序](../runner/worker.py)、[Dockerfile](../runner/Dockerfile) 和[按散列校验的 Linux 依赖](../runner/requirements.lock)。构建结果会写入 var/research-image。请核实镜像来源和 ID，拒绝使用他人提供的任意镜像。

```sh
sh tools/build_research_image.sh
export QUANTPACT_TEST_IMAGE="$(cat var/research-image)"
docker image inspect "$QUANTPACT_TEST_IMAGE" --format '{{.Id}}'
.venv/bin/python -m pytest -q tests/test_research_datasets.py tests/test_research_runner.py tests/test_research_budget.py
```

研发时使用单独的临时 HOME，预先在其中发布合成批次。示例会拒绝覆盖已有市场目录。宿主也要使用相同的隔离 HOME 和单独的 DSH_HOME。只在已停用通用文件、命令执行、联网和委派工具的本机模型会话中测试，插件不能替宿主撤销这些权限。

```sh
mkdir -p var/tmp
export HOME="$(mktemp -d "$PWD/var/research-home.XXXXXXXX")" TMPDIR="$PWD/var/tmp"
export DSH_HOME="$HOME/.dsh"
.venv/bin/python -c 'from tools.research_fixture import market, publish; publish(market.ROOT)'
.venv/bin/python -m quantpact.research_budget start --image "$QUANTPACT_TEST_IMAGE" --synthetic --plan-replays
.venv/bin/python -m quantpact.research_budget status
```

授权由使用者在本机发起，适用于当前工作区下能连接该服务的会话。默认仅允许市场汇总。确需逐股本机计算时由使用者在 start 命令加 `--allow-equity`。新 start 会替换旧授权，请先结束上一次研究。禁止将此命令交给模型自行执行。安装插件与模型设置沿用前文步骤。

**预留复跑。** 需要全部程序可复核时，在本机 start 加 `--plan-replays`。不加时沿用原预算模式。查询 research.plan 或本机 status，核对下表。

| 字段 | 含义 |
|---|---|
| summary_slots、equity_slots | 分别表示还可提交的汇总或逐股原程序上限。两者共享次数，不能相加。剩余时间可能进一步限制执行 |
| pending_replays | 等待真实复跑匹配的原尝试号。仅检查文件不会释放额度 |
| equity_pair_reserved | 允许逐股且尚无成功逐股原程序时，为其原程序和复跑保留 2 次、合计 20 秒 |
| reserved_seconds | 预留计算时间，已包含在 seconds_left 中，不额外增加总时长 |

只有汇总时最多可执行五组原程序和复跑。同时允许逐股时，初始最多可做四组汇总，另留一组逐股。先按必需的日期列表分组，把兼容的计数和标量一并计算。出现 REPLAY_RESERVED 时未启动容器、未扣次。查看待核验尝试、剩余时间及逐股预留，先完成需要的核验。遇到超时、失败或不一致时仍扣实际执行次数，预留无法保证失败重试成功。不要重开授权绕过上限。

> 加载 exploratory-research，研究合成数据最近 20 个有效观测日。逐日样本成交额严格增加且上涨家数占比严格下降有几次？给出事件日期、有效后续数和下一期回升、下降、持平次数，讨论覆盖变化与观测缺口。

| 工具 | 操作与边界 |
|---|---|
| describe_dataset | 传 market_daily_summary 或 equity_daily，可限定 as_of。核对字段单位、可用日期、样本限制、批次和 research 当前授权 |
| prepare_dataset | 传 dataset、run_id、as_of、batch_digest、observations，可选 fields。只返回清单和 dataset_id。日期必选，最多 24 个有效观测日 |
| run_research | 传 run_id、dataset_id、question、methodology、code。Python 从 rows 读取，向 result 赋值。仅允许[技能列出的指标和日期](../plugins/deepseek-harness/quantpact/skills/exploratory-research/SKILL.md)，禁止打印和生成文件。逐股计算返回 local_only，不回传指标 |

当次记录在 `~/.local/share/quantpact/research/<run_id>/attempt-NN/` 下，保留原始程序、问题、方法、快照引用、镜像、结果或失败类型。只有用户可在本地查看，禁止把目录授予代理。限 10 次且累计 300 秒，失败和取消也计次，计时包含容器启动和回收。重连、换快照不重置。用完后由使用者决定是否另开研究。

结束时执行 `.venv/bin/python -m quantpact.research_budget close`，再按需卸载插件。遇到 CLEANUP_FAILED 时先恢复本机 Docker，再执行 close。中断留下的任务会按记录的名称与标签核对后回收，已预留额度不返还。RUNNER_UNAVAILABLE 时核对镜像和本机 socket，禁止切换到宿主运行。BATCH_CHANGED 时停止，不沿用旧结果。关闭授权和卸载插件均保留已存研究记录。

## 阶段 D · 从证据到待审稿

**先决定授权范围。** 生成公众号初稿需在本次研究开始前明确开启读者稿授权。以下命令用于阶段 C 示例的合成批次，替换上文的 start 命令。不要在同一研究中重发 start。已有授权时先完成复核和保留，再开启下一项。逐股授权与读者稿授权独立，逐股结果始终仅限本机。

```sh
.venv/bin/python -m quantpact.research_budget start --image "$QUANTPACT_TEST_IMAGE" --synthetic --plan-replays --allow-reader-draft
.venv/bin/python -m quantpact.research_budget status
```

在 DSH 中完成一次自主研究，记下回执中的 run_id 和 attempt。随后可按下例提出请求。

> 加载 research-audit，对刚才的原始尝试调用 verify_research，复跑一次。核对有效后续分母、前视、样本选择、指数贡献和因果证据。加载 research-report，用原尝试号生成私人报告和授权的公众号初稿。只把读者稿交我审校，禁止发布。

| 操作 | 参数 | 结果与限制 |
|---|---|---|
| 核验证据 | verify_research，run_id、attempt，默认 replay=false | intact 表示输入、代码、环境、结果和快照与记录匹配，不扣次数。不得声称已复跑 |
| 自动复跑 | 同上，replay=true | 复用原代码与快照，扣一次预算。matched 表示本次重算一致，replay_attempt 指向新尝试。不得将其解释为因果或预测 |
| 私人报告 | generate_research_report，run_id、原 attempt | 需要最近一次复跑匹配。私人正文只写本机。无独立口径时标明仍需人工核实 |
| 读者初稿 | 同上，reader_draft=true | 另需授权、市场汇总及独立重算相符。仅返回读者稿和操作状态，published 恒为 false |

**数据口径。** 公共稿只采用[独立核算](../src/quantpact/research_audit.py)生成的五类事实。阶段 C [示例程序](research-examples-r28.md)给出了相应的指标键与日期。支持放量且上涨占比下降及其后续、上涨过半、成交和上涨占比同增、上涨占比极值、成交额中位数。按返回的整组指标和日期精确匹配。匹配能核对这些数字，不能证明原始代码的解释、动机或研究假设。其他指标可做私人探索。不得将同样的数值套用到另一种问题。

**失败处理。** EVIDENCE_CHANGED 须核对 first_difference 指向的原始文件。NOT_REPRODUCIBLE 表示缺少完整的成功尝试或使用旧记录。ENVIRONMENT_UNAVAILABLE 须核对原镜像和版本。REPLAY_MISMATCH 先查 first_difference 和新尝试，禁止自行放宽容差。Python random 初始种子为 28，第三方库的随机源仍须在程序内显式固定。REPLAY_REQUIRED 要求一次真实复跑。DRAFT_DENIED 或 INSUFFICIENT_EVIDENCE 时只能申请私人报告，不得自行另拟公开稿。不要自动重试耗尽预算。

**关闭并保留。** 先完成所有复跑和报告，关闭后插件不再访问该研究。若要保留，请把下方 RUN_ID 换成原授权返回的 24 位标识，仅在本地终端执行。

```sh
.venv/bin/python -m quantpact.research_budget close
.venv/bin/python -m quantpact.research_budget retain --run-id "$RUN_ID"
```

研究目录位于 `~/.local/share/quantpact/research/<run_id>/`。原始问题、方法和当前报告位于顶层，按尝试分开的报告与证据保存在 attempt-NN。顶层 reader-draft.md 是最近生成的读者稿。保留副本位于同级 retained/<run_id>，独立复制所引用快照和记录，不复制成员密钥、容器日志、临时图表等文件。重复保留同一记录不会新增副本。保留用于本机阅读，不恢复执行授权。开发副本合入后整轮清理，研发验收仅随仓库提交合成示例。
