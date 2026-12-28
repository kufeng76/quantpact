# QuantPact × DatumPact 总体架构与技术栈

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

**R15 本机个人试用版 · 架构评审稿**　面向日常研究、稿件审校和后续工程取舍。以 QuantPact 为主，覆盖它实际依赖的 DatumPact 能力。依据两仓同名标签 `baseline/2026-12-23-r15`，QuantPact `ad07cdf`，DatumPact `a0b4696`。包版本沿用旧号，复现时须同时记录两个提交。

[运行架构](#runtime) · [技术栈](#stack) · [市场与自选](#market) · [问答与写作](#writing) · [数契与指标](#dpr) · [存储与恢复](#storage) · [性能实测](#measure) · [优化顺序](#next) · [复验](#verify)

## 评审摘要

**建议保留单机模块化架构，先处理写作时的保存冲突、分析重复计算和行情修订可见性。** 当前的个人日频工作量还没有给出拆服务、迁移数据库或替换前端的充分理由。对使用者影响最大的三个场景如下。

| 日常场景 | 已核实的现象 | 优先动作 |
|---|---|---|
| 收盘时边更新边写稿 | 行情采集持有市场目录独占锁，保存也要取同一把锁。临时目录中模拟占锁，保存返回 409，解锁后同一请求返回 200 | 缩短发布锁持有时间，区分刷新忙、稿件冲突和批次过期 |
| 改几句话后等保存 | 保存会重新加载批次、计算市场、比对历史和选题。5,000 只 × 24 期合成样本中，保存中位数 516.8 ms，单独读批次 38.4 ms | 保存只做必要校验，预览与导出保留完整复核 |
| 回看上周的数据 | 增量刷新取得两个有效日期后会复用已有旧日线。更早的供应商修订可能暂时看不到 | 记录日级来源与最后复查时间，分批回查，保留修订前后证据 |

三项都可以在 QuantPact 内先做。若方向转向第三方数据产品交付，再单列数契批量查询的收益。本文将源码现状、本次离线测量、既有验收和建议分开，优化尚未实施。

<a id="runtime"></a>
## 1. 系统怎样运行

QuantPact 是单用户 Python 应用。浏览器连到本机 FastAPI，应用按命令选择不同工作台。日常入口用本机文件共享状态，收盘任务是独立的短时进程。只有指标产品链路需要启动完整的 DatumPact Runtime（下称 DPR）。两个工作台分开运行时都默认使用 8788，若同时打开需指定不同端口。

```mermaid
flowchart TB
    User["浏览器 · 本机地址"] --> Q["quantpact quotes · 日常工作台"]
    User --> W["quantpact web · 指标工作台"]
    Timer["macOS LaunchAgent"] --> Job["quotes-update"]
    Job --> U["市场与自选更新"]
    Q -->|手动更新| U
    U -->|请求| Provider["Tushare Pro · 巨潮资讯 · 中证指数"]
    U -->|市场集合比对| Lib["dpr.authoring.coverage · 进程内"]
    U -->|按目录独立写入| Local[("市场与自选 JSON")]
    Local --> Q
    Q --> R["市场分析 · 事实 · 选题"]
    R --> A["问答 · 审校 · 下期跟踪"]
    A --> Archive[("私人草稿 · 原批次 · Markdown")]
    A -.->|按需分类| LLM["本机模型或显式选用的云模型"]
    W -.->|按需分类| LLM
    Input["合成七表或已核验试点"] --> Engine["DailyEngine · 成员与指标计算"]
    Engine --> Snap[("只读 SQLite 快照")]
    W -->|看板 REST| Rest["DPR serve 子进程"]
    W -->|助手 MCP| MCP["DPR mcp 子进程"]
    Rest --> Runtime["共用执行逻辑 · 授权与质量检查"]
    MCP --> Runtime
    Runtime -->|只读| Snap
```

图中实线表示主要调用或数据流，虚线表示可选模型调用。两个 DPR 子进程加载相同的执行逻辑，图中的共用执行逻辑没有单独部署。Studio 是数契独立的制作与管理界面，启动日常工作台无需运行 Studio。

### 1.1 先区分三个数据范围

| 项目 | 市场研究 | 我的自选 | 指标产品与试点 |
|---|---|---|---|
| 常用入口 | `quotes` → `/` | 同一服务 → `/?pool=watch` | `web`、`verify`、`pilot`、`trial` |
| 研究对象 | 各日实际收到的合格沪深样本 | **当前**自选名单回看历史 | 指定日期和股票池版本，合成池或试点池 |
| 缺失处理 | 覆盖门槛、共同样本、排除项、缺失边界 | 任一已返回日缺成员时拒绝该批，整日未返回仍需辨别 | 日历、交易状态、应到清单、成员与实到记录对账 |
| MA20 | 最近 20 个观测日都有记录，使用未复权收盘价 | 该视图主算交易、涨、跌、平 | 最近 20 根有效交易日线，收盘价乘复权因子，严格高于均线 |
| 数据交付 | Python 直接计算，使用数契集合比对函数 | 本机名单与行情文件 | 六个 DPS 产品，REST 与 MCP 分别查询 |
| 主要凭据 | 批次摘要、日期、范围、公式、分母 | 名单 revision、数据摘要、实际截止日 | 快照摘要、池版本、来源修订、产品版本、状态与 trace_id |

**直接影响**　市场页的“站上均线占比”和指标工作台的同名统计可能同时正确、数值不同。先对齐样本、停牌、日期窗口、复权和分母，再比较结果。市场助手回答问题也不会自动取得六个产品的授权与追踪记录。

### 1.2 入口和进程边界

| 命令 | 行为与副作用 |
|---|---|
| `quantpact quotes` | 读取现有样本缓存，挂载市场、自选和模型设置。默认监听 `127.0.0.1:8788`。网页上可主动采集 |
| `quotes --refresh` | 启动前刷新固定篮子的 `daily-view`，对应 `?pool=sample`。市场更新另有 `/api/market/update` |
| `quotes-schedule` / `quotes-update` | 前者安装当前用户的 LaunchAgent，后者定时先检查市场、再检查自选。加 `--now` 只刷新自选 |
| `ingest` / `daily` | 校验七表 / 本地计算。仅在指定 `daily --out` 时发布整批快照 |
| `web` / `verify` / `prepare` | 指标工作台 / 双协议对照 / 给独立客户端准备模拟宿主 |
| `pilot` / `pilot --rehearse` / `reconcile --rehearse` | 真实固定池采集核验 / 模拟采集 / 对五日手算预期及名单做抽查 |
| `trial` / 旧版 ZIP | 独立 MOCK20 模拟体验。不能用它验收当前真实研究入口 |

入口依据见 [CLI](../src/quantpact/cli.py)、[启动脚本](../tools/启动工作台.command)、[日常工作台](../src/quantpact/quotes.py)、指标工作台（历史路径 `src/quantpact/web.py`） 和 [调度定义](../src/quantpact/schedule.py)。

<a id="stack"></a>
## 2. 技术栈与部署依赖

下表数字取自 [QuantPact 锁文件](../uv.lock)，运行环境为本次本机 Python 3.13.12。声明范围见 [pyproject.toml](../pyproject.toml)。兄弟仓库独立锁定依赖，例如应用环境的 Starlette 为 1.11.2，数契独立开发环境锁定 1.10.0。

| 层 | 采用技术 | 实际用途与选型影响 |
|---|---|---|
| 运行与构建 | Python ≥3.11、uv、Hatchling、argparse | 两个独立虚拟环境，QuantPact 通过 `../datumpact` 路径安装运行包。wheel 包含产品、模拟输入及应用资源 |
| Web 服务 | FastAPI 0.168.3、Starlette 1.11.2、Uvicorn 0.58.0 | ASGI、同步路由与异步模型请求共存。部分异步接口用线程池执行分析，CPU 工作量仍在服务进程内 |
| 展示层 | Jinja2 3.1.6、原生 HTML/CSS、JavaScript、ES 模块、SVG | 服务端输出页面，浏览器负责局部交互、引用、自动保存、图形和下载。无需前端构建服务 |
| 采集与协议 | HTTPX 0.29.0、MCP Python SDK 1.30.0 | Tushare 用项目内的 HTTP 客户端，REST 用本机 HTTP，MCP 用 stdio。三个通道的超时与错误语义不同 |
| 业务计算 | Python 字典与集合、Decimal、Fraction、statistics | 集合求交、逐只计算、排序与对账，试点用有理数独立复算。修改数值类型须验证阈值和舍入 |
| 契约与验证 | Pydantic 2.14.4、PyYAML 6.0.5、jsonschema 4.26.0、DPS v0.1 | Pydantic 用于模型输出、配置及部分请求。市场接口仍有多处 `body: dict` 手工验证。DPS 产品另有两端契约和执行规则 |
| 数据产品 | datumpact-runtime 0.2.0a2、SQLite、参数化 SQL | 市场只导入集合比对工具。指标侧由 DPR 管理产品包、宿主、权限和结果 |
| 模型 | litellm-core 1.114.2、Ollama、可选 DeepSeek / 百炼 / OpenAI | 模型分类，规则校验。正文、事实和引用由本机逻辑构造 |
| 本机状态 | JSON、CSV、SQLite、Markdown、SHA-256、临时文件替换、fcntl.flock | 单用户部署简单。整体文件重读、互斥范围和历史留存是主要取舍 |
| 凭据与系统 | keyring 25.7.0、系统钥匙串、用户专属令牌文件、launchd、zsh | 自动调度与启动器面向 macOS，目录锁依赖 POSIX。Python 版本兼容不代表整套应用跨平台 |
| 验证 | pytest 9.2.0、HTTPX MockTransport / ASGITransport、Node 内置测试、本机回放脚本 | 区分纯计算、模拟协议、真实本机子进程、编辑交互和历史回放。Node 用于前端测试 |

**依赖风险**　同版本号下数契源码会变化，单靠包版本难以还原。R15 安装说明要求必要时重装路径依赖。本次按相对路径逐个比对数契 `src/dpr` 下的 Python 源文件与 QuantPact 虚拟环境安装副本，未发现差异。该检查未覆盖所有打包资源。操作见 [R15 使用手册](baseline-r15.md)。

<a id="market"></a>
## 3. 日常行情、样本和计算

### 3.1 一次收盘更新

1. **触发。** [schedule.py](../src/quantpact/schedule.py) 在加载、指定时刻和每 900 秒唤起。应用按北京时间工作日 16:30、17:30、19:30 判断时段，按开关、时段和已到日期去重。工作日判断不能识别全部节假日。
2. **建立参考。** [stock_names.py](../src/quantpact/stock_names.py) 从巨潮资讯读取证券目录、名称和拼音首字母。市场筛选沪深代码并排除 689 段，要求参考目录至少 4,000 个。当前目录不能证明过去某日应交易的完整名单。
3. **取日线。** [market.capture](../src/quantpact/market.py) 最多回扫 60 个自然日，跳过周末，目标 24 期，少于 20 期停止。按日取收盘、参考昨收和成交额，校验日期、重复、金额和交集。新取日期的交集至少达到参考目录的 90%，分母为参考目录数量。
4. **复用与补充。** 找到两个有效日期后，命中上次批次的历史日期直接复用。指数可取四个宽基和十个行业指数，另尝试行业分类和最新一日涨跌停价格。可选字段失败允许降级。行业映射来自本次取得的在市资料，未重建历史每一日的行业归属。
5. **发布。** 日期回退、核心校验失败等情形保留上一份行情。成功时先按需保留留题结果，再用同目录临时文件替换 `latest.json`，另写 `status.json`。最新行情、尝试时间和任务退出码要分别看。
6. **自选。** [watchlist.py](../src/quantpact/watchlist.py) 独立持锁，最多 100 只。按股票拉取包含首尾的 45 个自然日，至少有 20 个完整日期。调整名单时能从已有记录提取完整子集就复用，否则等待刷新。用当前名单看旧日不能还原当日实际持有或关注的名单。

[ProClient](../src/quantpact/providers/pro.py) 串行限速，默认请求间隔 1.25 秒，有分页上限、冲突去重和按响应分类的重试。市场更新显式设为每页 6,000、请求重试次数 0，后续调度时段仍可再尝试。作为量级参考，100 只自选每只一请求，仅首次到末次发起的间隔下限约 124 秒，未计网络、额外分页和重试。这是配置推算。

### 3.2 从日线到四类研究问题

| 计算层 | 输入与产出 | 代码入口 |
|---|---|---|
| 日内概览 | 当日上涨、下跌、平盘、涨幅分箱、板块、未复权均线、样本覆盖 | [market.analyze](../src/quantpact/market.py) |
| 事实表 | 事实 ID、批次、日期集合、范围、公式、原值、显示值、单位、分子分母、缺失原因及版本 | [facts.py](../src/quantpact/facts.py) |
| 续涨与板块 | 对齐可比成员，区分转涨、持续上涨、退出上涨和持续未涨，比较板块贡献及前窗 | [lenses.py](../src/quantpact/lenses.py)、[depth.py](../src/quantpact/depth.py) |
| 成交结构 | 两期共同样本逐只求差，按净变化方向检查 0.5%、1%、2% 三档，临界并列全部纳入。统一名单再交叉分组 | [turnover.py](../src/quantpact/turnover.py)、[cross_section.py](../src/quantpact/cross_section.py) |
| 此前上涨次数 | 七期共同成员，前五期分 0–1、2–3、4–5 次三组，末两期仅比较。分组合计加排除项应回到两期共同样本 | [history_groups.py](../src/quantpact/history_groups.py) |
| 跟踪 | 保留题型、原窗口及依据。上涨次数题按原名单回访，成交交叉题按原规则重排，两者回答不同问题 | [followup.py](../src/quantpact/followup.py)、[history_followup.py](../src/quantpact/history_followup.py) |

举例见 [R15 交付记录](STATUS.md)。同一研究日，两期共同样本 5,215 只，净减 617 家。七期共同样本 5,211 只，三组净变化分别为 +8、−282、−342，合计 −616。余下 4 只合计 −1，才和两期总体对上。若在缓存或生成稿件时仅按日期复用数字，这个区别就会丢失。

<a id="writing"></a>
## 4. 问答、草稿和私人审校

### 4.1 助手怎样得到答案

市场工作台的 [research.mount](../src/quantpact/research.py) 负责页面、接口和应用流程。首次加载调用 `market.load → analyze → tracked → 选题排序 → Jinja2`。浏览器从 [research.js](../src/quantpact/static/research.js) 发起后续请求，默认携带 `day`、`digest` 和 `issue15: true`。

- **市场提问。** 预设问题直接选指标。自由输入先核对日期、问题范围和关键词，必要时由模型给出意图、日期指代和窗口。服务端再检查允许的意图，用本地分析结果组装回答。选择过期或日期不合时拒绝，模型不可用时保留部分规则和快捷问题。
- **指标提问。** chat.py（历史路径 `src/quantpact/chat.py`） 和 assistant.py（历史路径 `src/quantpact/assistant.py`） 管理上下文、计划和确认，确认后的查询通过 MCP 获取产品事实。切换会话、试点回执或核验依据时需重新检查。
- **模型看到什么。** [model.classify](../src/quantpact/model.py) 的用户载荷是问题原文、所选年份、前一指标。市场路径前一指标为空。自由输入本身可能含私人信息。模型无需访问行情文件或执行 SQL。另有 [outline.suggest](../src/quantpact/outline.py) 仅在本机模型可用时按题型和信号建议结构，输出受限于顺序和标题样式。
- **配置。** 默认 Ollama 本机 11434，默认模型名 `qwen3.8:27b`。网页选择云服务需确认，显式 YAML 选云端需 `allow_cloud`。配置版本和当前模型检查用于避免旧标签页误发。参见 [llm_config.py](../src/quantpact/llm_config.py) 和 [model_settings.py](../src/quantpact/model_settings.py)。

### 4.2 从事实到成稿

```mermaid
sequenceDiagram
    participant U as 浏览器
    participant R as 研究接口
    participant S as 批次与草稿目录
    participant C as 分析与成稿函数
    U->>R: save  日期、摘要、题型、版本、编辑内容
    R->>S: 获取市场锁，读取并校验最新批次
    R->>C: current 和 context 重算事实与选题
    R->>S: 比对版本并写当前稿或冲突副本
    R-->>U: 新版本或 409
    U->>R: preview
    R->>C: 校验稿件版本、引用和当前依据，构造成稿
    R-->>U: 读者预览、待核项、审校摘要
    U->>R: export  审校摘要与三项确认
    R->>S: 持锁重新检查行情与草稿
    R->>C: 重建预览并比对摘要
    R->>S: 归档批次与 Markdown
    R-->>U: 返回同一份文本
```

| 接口组 | 关键行为及边界 |
|---|---|
| `/api/market/update`、`schedule`、`pin` | 采集、切换自动更新、记录下期问题。留题核对当前批次 |
| `/api/market/ask`、`suggest`、`feature-options` | 指标回答、可选本机结构建议、不同观察组下的稿件选项 |
| `/api/market/save`、`restore` | 前端停输 600 ms 后串行保存。服务端以日期与题型定位目录，批次和稿件格式定位文件。过期写入生成冲突副本。恢复返回当前稿和最多十个其他文件 |
| `/api/market/preview`、`export` | 引用必须属于当前题型的可用事实。手填数字等内容可触发待核。导出时必须没有待核项、审校摘要相同且三项均严格为真 |
| `/api/watchlist`、`/api/watchlist/refresh` | 名单 revision 保护多页面修改，名单和行情在同一文件中提交 |
| `/models`、`/api/models/*` | 查看选择、列出本地模型、测试、保存及删除配置。测试连接可能触发模型调用 |

**稿件历史的粒度**　[草稿存储](../src/quantpact/drafts.py) 对同一日期、题型、批次和稿件格式的正常保存递增版本并覆盖当前文件。旧批次、旧格式及冲突副本可另行恢复。每一次自动保存并没有独立的永久版本。需要逐次撤回时，可增加显式检查点或有限历史，避免每个按键都产生一套归档。

**代码维护边界**　[选题](../src/quantpact/stories.py) → [成交交叉决策](../src/quantpact/cross_stories.py) → [分组决策](../src/quantpact/history_stories.py)。[R15 成稿](../src/quantpact/history_article.py) 处理上涨次数题，其他三题委托 [build_feature](../src/quantpact/cross_article.py)，复用 [主稿逻辑](../src/quantpact/lead_article.py) 和 [渲染逻辑](../src/quantpact/market_editorial.py)。历史分支仍参与回放和草稿恢复，整理时须保留旧版本读取能力。

<a id="dpr"></a>
## 5. DatumPact 的实际接入深度

### 5.1 两种接入方式

| 接入点 | 现状 | 责任边界 |
|---|---|---|
| 进程内库 | [market.py](../src/quantpact/market.py) 导入 `dpr.authoring.coverage.compare_members`，计算参考集合与实到集合差异 | 数契报告成员差异，应用决定参考目录、90% 门槛、是否发布和如何解释 |
| 宿主与协议 | dpr_client.py（历史路径 `src/quantpact/dpr_client.py`） 通过 `dpr.runtime.Host` 安装、试跑、批准并激活产品，demo.clients（历史路径 `src/quantpact/demo.py`） 启动 REST 与 MCP 子进程 | 应用提供快照、产品包、身份与股票池，数契执行授权、清单、质量规则、只读 SQL 和结果校验 |

这两处接入说明，**数契能独立运行，QuantPact 当前安装依赖数契，但日常研究不依赖常驻数契服务**。数契的 Studio、控制台、其他数据源连接器没有进入日常市场请求。通用工具与行业算法的分工见 [协作记录](datumpact.md)。

### 5.2 七表怎样变成六个产品

1. [inputs.py](../src/quantpact/inputs.py) 校验 [七份 CSV](../examples/daily)。`members` 给出池成员有效期，`listings` 给出上市区间，`calendar` 确定开市日，`sessions` 确定交易和停牌，`bars` 提供收盘与参考昨收，`factors` 提供复权因子，`manifest` 给出批次状态、应到数量和修订。
2. [universe.py](../src/quantpact/universe.py) 与 [indicators.py](../src/quantpact/indicators.py) 推导时点成员及应交易名单，核对实到证券。市场方向和趋势分组计算。仅历史因子缺失时可能保留当日方向，同时阻断趋势。
3. [snapshot.py](../src/quantpact/snapshot.py) 将单池批次写入暂存 SQLite，做完整性检查，记录输入摘要、快照摘要及算法标识。按发布元数据确定目录，保存只读快照。[schema.sql](../src/quantpact/schema.sql) 中 `evidence` 存成员及修订，两张 `*_batch` 存就绪状态和预期数，两张 `*_flags` 存逐只计算结果。
4. 每个 产品目录（历史路径 `products`） 包含 ODPS 描述、源和结果两份 ODCS 契约、`runtime.yaml` 查询绑定及 `query.sql`。例如 上涨家数绑定（历史路径 `products/market.up_count/runtime.yaml`） 使用 `day + pool_id`、角色 `pool_reader`、授权池列表、同一快照和 5 秒执行预算。SQL（历史路径 `products/market.up_count/query.sql`） 只统计方向标志。复权、证券资格和指标公式归应用负责。
5. 选中样例时，`Workspace` 在临时目录创建宿主，REST 经本机动态端口发送 Bearer 请求，MCP 采用标准输入输出。两者用同一宿主配置和只读快照。切换样例关闭旧会话。命令 `prepare` 另可生成独立的模拟宿主。
6. evidence.py（历史路径 `src/quantpact/evidence.py`） 核对状态、版本、字段、值和追踪编号。[report.py](../src/quantpact/report.py) 再核对同日、同池、同快照及计数关系。市场事实与产品事实各有一个 `Fact` 类型，前者重公式和分母，后者重请求、版本与追踪。

| 产品组 | 产品 ID | 必须满足的关系 |
|---|---|---|
| 市场方向 | `market.traded_count`、`market.up_count`、`market.down_count`、`market.flat_count` | 上涨 + 下跌 + 平盘 = 参与交易 |
| 趋势 | `trend.ma20_eligible_count`、`trend.above_ma20_count` | 站上均线 ≤ 合格样本 ≤ 参与交易。合格样本为零时，比例不可算 |

### 5.3 数契内部的检查顺序

以下相对路径从同级仓库 `../datumpact/src/dpr/` 起算。

| 模块 | 在该链路的职责 |
|---|---|
| `contracts/loader.py`、`contracts/sql.py` | 加载产品和契约、检查 SQL 与执行计划 |
| `runtime/catalog.py`、`runtime/host.py` | 安装、版本与激活状态、连接绑定、试跑和回退 |
| `api/rest.py`、`api/mcp_server.py`、`runtime/service.py` | 适配外部请求、解析身份和产品，进入共用服务 |
| `runtime/policy.py`、`runtime/executor.py`、`connectors/sqlite.py` | 授权与日期检查在读取之前，随后在同一读取范围依次查清单、跑质量规则、执行查询及校验输出 |
| `runtime/events.py` | 执行事件与追踪，按产品、版本和状态定位问题 |

只有 `OK` 可以带 `data`，有效零值可以使用。`NOT_READY` 表示缺少就绪依据，`CHECK_FAILED` 表示检查失败，`FORBIDDEN` 表示无权访问。超时、源不可用、输出异常也不得补零。双协议一致说明交付一致，仍需另行验证算法和上游数据。

**试点额外校验。** pilot.check / verify（历史路径 `src/quantpact/pilot.py`） 使用 Fraction 独立顺序复算，最近 20 个开市日 × 6 项 × 2 个协议，共 240 个不同追踪编号，全部一致后写 `current.json`。模拟演练另由 business_checks.py（历史路径 `src/quantpact/business_checks.py`） 对固定五日预期和参与名单抽查。真实市场日常更新不会生成这份试点回执。

**复用边界。** 指标看板客户端最多并发 3 个查询，保留最多 20 个完整历史日。所选日重新查询，不完整或异常时清理历史，工作区使用前后校验快照摘要。20 日完全不重叠的窗口可能触发 120 次产品查询。这一开销只属于指标链路。历史计时见 [指标看板基准](acceptance.md)。

<a id="storage"></a>
## 6. 数据存储、权限和恢复

下表前五行均相对于 `~/.local/share/quantpact/`，只描述结构，无需打开个人数据。

| 位置 | 保存内容 | 一致性与局限 |
|---|---|---|
| `market/latest.json`、`status.json`、`names.json` | 最新市场窗口、调度与更新结果、参考目录 | 批次含 SHA-256，读时重算。状态与批次分别替换，任务中断时可短暂不一致 |
| `market/drafts/`、`market/followups/` | 工作稿、冲突副本、留题及锚点输入 | 草稿绑定摘要。留题保存特定输入，不等价于全量永久行情档案 |
| `market/editions/` | 已导出的 Markdown 及按摘要命名的原批次 JSON | 首次归档用硬链接保留当时的 `latest.json`，后续以文件替换方式发布新批次。原地写旧文件可能影响硬链接 |
| `watchlist/watch.json`、`names.json`、`daily-view/quotes.json` | 名单及日线、搜索目录、固定篮子缓存 | 市场与自选各有目录和独立锁，两个截止日可能不同 |
| `tushare/captures/`、`releases/`、`current.json` | 试点采集、只读快照和核验回执 | 以通过复算的回执为准。离线演练另用工程内 `var/rehearsal` |
| 工程内 `var/workbench/`、系统临时目录 | 模拟快照、工作区和按需启动的临时宿主 | 独立 `prepare` 创建的宿主需按自己的目录备份 |
| `~/.config/quantpact/` 与系统凭据库 | Tushare 令牌文件、模型偏好、云模型密钥 | 模型设置 JSON 不保存 API Key。密钥可由系统凭据库或环境提供，行情令牌另行管理 |

**本机访问。** 日常服务只绑定回环地址。应用使用 TrustedHost、页面随机令牌、Origin 检查及页面缓存限制，模型配置另有请求校验。文件锁按目录工作，同一目录内非阻塞取独占锁，竞争会立刻失败。所述机制面向单个本机用户，未验证跨用户隔离、远程部署或公网访问。

**出站边界。** 取数时 Tushare 会接收对应查询，自选拉取包含证券代码。巨潮提供目录，中证提供指数。模型分类可能发送问题原文，启用云端前应检查问题内容。当前为私人 Markdown 审校，技术验收未覆盖行情公开传播授权、公众号直发或自动交易。

**恢复边界。** [local_snapshot.py](../tools/local_snapshot.py) 提供停写后的备份、逐文件校验和新目录恢复，手册要求暂停两个自动更新开关并退出服务。备份不含凭据、浏览器未保存内容、另存下载和独立宿主。当前为手动、同盘、明文副本，不能覆盖整机丢失。恢复步骤与既有演练结果见 [版本手册](baseline-r15.md) 和 [联合验收](phase-acceptance-r15.md)。

<a id="measure"></a>
## 7. 本次离线测量与复现

### 7.1 写作路径的时间花在哪里

使用本机 Python 3.13.12、临时目录、5,000 个合成代码 × 24 个工作日，共 120,000 条记录。批次 JSON 约 4.09 MB。各操作串行执行 8 次，舍弃首次，报告其余 7 次的中位数与范围。接口走 HTTPX ASGITransport，不经过网络和浏览器。未调用模型，未连接行情商，未读私人批次，未加载历史留题。样本用于定位相对开销，不代表真实使用的 P95。

| 操作 | 中位数 | 7 次范围 | 包含内容 |
|---|---:|---:|---|
| `market.load` | 38.4 ms | 37.7–39.3 ms | 读取、解析 JSON 和校验摘要 |
| `market.analyze` | 418.0 ms | 414.7–425.8 ms | 对已载入的同一批次生成多类分析 |
| 首页 `GET /` | 478.2 ms | 473.9–493.2 ms | 读取、分析、选题与模板响应 |
| 预设问答 `ask` | 522.9 ms | 502.8–565.0 ms | R15 上下文与趋势预设问题 |
| 草稿保存 `save` | 516.8 ms | 513.3–521.2 ms | 持锁核对上下文并递增草稿版本 |
| 预览 `preview` | 516.8 ms | 495.0–532.1 ms | 复核已存板块稿并生成审校结果 |

各行是独立操作，不能相加。前端 600 ms 停输等待另计。以这次保存中位数估算，停笔到显示已保存约 1.1 秒，尚未计浏览器调度和竞争。

第二轮对同一输入包裹函数计时，`analyze` 中位 443.0 ms，其中 `turnover_context` 261.0 ms，约占 59%。`analyze_depth` 44.6 ms，`build_facts` 38.3 ms，`add_history` 28.8 ms，`analyze_lenses` 5.1 ms。成交分析要计算本期和最多 20 个此前窗口，并对最近若干期交叉分组。**优先减少不需要的计算次数**，之后再判断是否优化排序或存储。两轮计时分开，子函数时间包含其内部调用。

### 7.2 两个边界实验

| 实验 | 本次观察 | 能说明的范围 |
|---|---|---|
| 使用 [test_research.py](../tests/test_research.py) 的临时批次，先占用 `refresh_lock(root)`，再发有效的 R15 板块稿保存请求 | 持锁时 409，提示“未能保存，请检查输入或稍后重试”，解锁后原请求 200 | 复现锁竞争与提示不明确。没有测量真实发生频率，不能据此断言已丢稿 |
| 保留上次完整批次，让模拟提供方把全部日期第一只证券收盘从 11 改为 99，以同一截止日再次 `capture` | 仅请求 1 月 6 日、5 日，二者变为 99，1 月 2 日仍为 11 | 复现较早修订暂不可见。文件摘要可以正确通过，仍无法证明供应商没有改过历史 |

### 7.3 维护成本的证据

对 `src/quantpact` 下 54 个 Python 文件静态解析相对导入，包括函数体内导入。只看模块顶层未发现环，计入延迟导入后有 20 个模块可以沿依赖路径相互到达，含 8 对直接双向依赖。该统计描述代码耦合，不代表这些模块启动时会报错。

- `quotes` 挂载 `research` 和 `watchlist`，后两者反过来从 `quotes` 取时区、摘要或报价函数。
- `market.analyze` 调用 `depth`、`lenses`、`turnover`，这些模块反向引用 `market.board`。
- `followup` 需要成交与交叉分析，计算模块又复用其中的 `rising`。通用计算、文件读写和业务编排放在一起，提高了修改成本。

<a id="next"></a>
## 8. 建议的优化顺序

优先级按个人研究和私人审校场景排列。下面均为建议，不代表已立项或已经达到目标。

| 顺序 | 优化项和取舍 | 最小改动 | 验收办法 |
|---|---|---|---|
| 1 | **刷新期间允许保存，避免混批** | 用独立采集锁防止重复抓取，在市场发布锁外准备候选数据，短暂获取市场发布锁并再次核对旧摘要和状态。对刷新忙、批次已变、草稿冲突返回不同原因 | 用阻塞的模拟提供方并发保存。采集期间能保存旧批次稿，发布后旧摘要被拒。新旧批次不串稿，用户输入保留，冲突副本可恢复 |
| 2 | **草稿保存减少重算** | 先提取纯分析结果，以批次摘要、日期、算法版本为键做有界复用。保存仅取可用题型等必要信息。留题、排序和稿件状态动态读取 | 相同负载下先以保存中位数低于 150 ms 为试验目标。连续改稿、过期版本、变更留题、改组和同日换批都验证。预览与导出校验保持完整 |
| 3 | **让历史修订可见** | 每日记录获取时间、日级摘要、是否复用及最近复查时间，按额度轮换回查。变动时列出影响日期、留题和归档，保留旧依据 | 模拟第 3、7、20 期价格和成员修订，验证计划回查能发现、旧稿仍能复算、受影响稿件必须重新审校。统计额外请求数 |
| 4 | **缩小故障影响** | 分开记录市场、自选的目标日、实际日、成功时间、失败阶段、重试次数和锁冲突。启动时对比状态与最新批次 | 模拟市场失败但自选成功、发布后状态写入中断、休市和延迟，均能区分。诊断不写问题原文、密钥或证券明细 |
| 5 | **补足恢复能力** | 为重要审校增加草稿检查点，为工作目录安排独立介质的加密副本并定期在隔离目录恢复 | 记录允许丢失的最大时间与实际恢复时间，抽检稿件、留题、批次摘要和重算结果，恢复时不启动正式调度 |
| 6 | **减少跨模块耦合** | 先移出摘要、时区、板块分类和上涨集合等无副作用函数。再分离 HTTP 请求校验、研究计算、选题、稿件存储。用明确格式字段和旧输入适配替代多组布尔开关 | 静态导入环缩小，四题预览与历史稿读取保持一致。跨版本样本回放通过，差异逐项解释 |
| 7 | **按实际需求优化 DPR** | 若独立客户或长窗口查询增多，再测试批量查询与现有并发方式。通用需求在数契侧用非金融样例验证 | 比较相同批次、身份、窗口下冷启动和 P95。逐项权限、错误状态、追踪及撤权行为全部保留 |

### 8.1 实现前要守住的约束

- **缓存只放可以安全复用的内容。** 当前 `current` 会给分析字典写入 `tracked`、`updates` 和 `decision` 等请求状态。直接缓存整份可变字典容易把一个请求的选择带到另一个请求。先分离不可变统计，再生成每次请求独有的视图。不能仅按日期缓存。
- **保存和导出分开。** 保存时继续核对批次、题型资格、输入格式、版本和冲突。导出必须复算并核对引用、审校摘要、待核项和三次确认。写入锁内重新检查最新状态，不能靠浏览器按钮禁用维持一致性。
- **历史语义不可混合。** 参考目录、七期交集、固定名单和滚动组显式标记。行情批次摘要覆盖采集时间，重复采集即使行情相同也可能换摘要。可另外计算内容摘要识别是否真的变动，保留原始批次身份和审校绑定。
- **发布与状态相互校验。** `market.update` 捕获部分异常后只更新消息，`quotes-update` 最终显式失败退出主要取决于自选状态。不能只用 launchd 退出码判断市场成功。建议分别输出结构化结果，对未到时间、休市、等待与失败分别处理。

### 8.2 什么时候值得换技术

| 决策 | 当前建议 | 重新评估的触发条件 |
|---|---|---|
| JSON 与 SQLite | 先保留 JSON 批次和 SQLite 只读产品快照。先做日级索引试验 | 需要多年跨批检索、逐日修订查询，或测量显示读写已是主要开销 |
| Python 计算 | 先消除不相关计算，按日复用成交窗口，保留 Decimal 对照 | 完整分析在目标规模上仍太慢，再用同一数据集比较列式计算，验证并列、精度、缺失和时点成员 |
| 前端框架 | 先把编辑器状态、网络请求、自动保存和预览分为独立模块 | 多人协作、复杂撤销或页面状态联动让维护成本持续上升 |
| 后台与服务拆分 | 保留本机 Web 和独立调度任务，缩短写锁 | 引入多人鉴权、异机任务、并发资源隔离或可靠重试后，再评估服务和队列 |
| 数契产品化 | 先统一事实的来源、版本、日期范围、分母和缺失语义，保留各自算法 | 同一指标出现第二个独立消费方，需要可审核发布、统一授权及追踪，才增加 DPS 产品 |

**建议下一轮只做一条闭环。** 同一台机器同时触发模拟刷新和编辑，记录保存时延、冲突原因、是否需要手工恢复、旧摘要能否导出。先解决锁竞争和保存重算，再重复相同试验。若近期主要用途是历史研究或跨期文章，优先把第 3 项提前，先明确历史修订覆盖。

<a id="verify"></a>
## 9. 验证记录与复用方法

**本次核对**　两仓提交和标签、依赖锁文件、源码、接口、前端控制逻辑、SQL 与产品包。隔离 HOME 运行 QuantPact 测试，首轮 415 项通过，10 项因命令行子进程找不到 `quantpact` 失败。将虚拟环境的 bin 目录加入 PATH 后，按受影响文件分两组复跑，分别 44 和 71 项全部通过，覆盖首轮 10 项。合并覆盖 Python 425 项，Node 9 项通过。没有修改测试或业务实现。

**沿用历史记录**　[联合验收报告](phase-acceptance-r15.md) 中的 DatumPact 默认、M1、M2 各 267 项、双协议 6/6、个人备份恢复以及真实工作台验证来自固化时的检查。本次没有重跑数契全套验收、访问真实行情、请求云模型、修改定时任务或读写私人稿件。主观稿件质量、生产部署和长期稳定性仍须独立评估。

### 常用回归命令

在两仓配套安装后，从 QuantPact 根目录运行。以下 `verify` 使用内置合成样本并在本机创建工作区。

```sh
uv run --locked pytest -q
node --test tests/*.test.mjs
uv run --locked quantpact verify --sample daily --day 2026-12-16
uv run --locked quantpact verify --sample fault --day 2026-12-11
```

重点用例见 [市场](../tests/test_research.py)、[草稿](../tests/test_research_drafts.py)、[分组](../tests/test_history_groups.py)、[留题](../tests/test_followup.py)、[自选](../tests/test_watchlist.py)、双协议与修订（历史路径 `tests/test_end_to_end.py`）、[备份恢复](../tests/test_local_snapshot.py)。

<details>
<summary>复现第 7 节的接口计时 · 在仓库根目录执行，使用临时合成数据</summary>

```sh
env -u QUANTPACT_LLM_CONFIG .venv/bin/python - <<'PY'
import asyncio, httpx, re, statistics, time
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date, timedelta
from quantpact import market, quotes, model_settings

async def run(root):
    model_settings.SETTINGS = root/'config.json'
    codes = [f'{prefix}{i:03d}.{ex}' for prefix,ex in
             [('600','SH'),('601','SH'),('688','SH'),('000','SZ'),('300','SZ')] for i in range(1000)]
    days = {}
    d = date(2026,12,22)
    while len(days)<24:
        if d.weekday()<5:
            k=len(days)
            days[str(d)]={c:[str(98+(i*7+k*(i%7+1))%5),'100',str(10000+(i*17+k*31)%2000)] for i,c in enumerate(codes)}
        d-=timedelta(days=1)
    batch=market.publish(root,dict(days=days,reference=codes,empty=[],indices={},sectors={},industries={},limits=None,source='tushare.daily',fetched='2026-12-22T16:31:00+08:00'))
    print('bytes',(root/'latest.json').stat().st_size)
    app=quotes.create_app(None,watch_root=root/'watch',market_root=root)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as web:
        page=await web.get('/')
        web.headers['X-QuantPact']=re.search('name="market-token" content="([^"]+)"',page.text)[1]
        body=dict(digest=batch['digest'],day=max(days),issue15=True,topic='board',notes='观察记录')
        for op in ['load','analyze','home','ask','save','preview']:
            times=[]
            for i in range(8):
                start=time.perf_counter()
                if op=='load': market.load(root)
                elif op=='analyze': market.analyze(batch)
                else:
                    r=await web.get('/') if op=='home' else await web.post('/api/market/'+op,json=dict(body,preset='trend'))
                    r.raise_for_status()
                    if op=='save': body['version']=r.json()['version']
                times.append(round((time.perf_counter()-start)*1000,1))
            print(op, statistics.median(times[1:]), times[1:],flush=True)
with TemporaryDirectory() as t: asyncio.run(run(Path(t)))
PY
```

如需重新测量内部函数，将脚本中从 `app=quotes.create_app` 到 `with TemporaryDirectory()` 之前的部分替换为下列代码。仅本次 Python 进程生效。

```python
    import importlib
    times={}
    def wrap(mod, func):
        m=importlib.import_module('quantpact.'+mod)
        orig=getattr(m,func)
        times[func]=[]
        def clocked(*args,**kwargs):
            start=time.perf_counter()
            result=orig(*args,**kwargs)
            times[func].append((time.perf_counter()-start)*1000)
            return result
        setattr(m,func,clocked)
    for mod,func in [('facts','build_facts'),('lenses','analyze_lenses'),('depth','analyze_depth'),('turnover','turnover_context'),('history_groups','add_history'),('market','analyze')]:
        wrap(mod,func)
    for i in range(8): market.analyze(batch)
    for k,v in times.items(): print(k,len(v),round(statistics.median(v[1:]),1))
```

</details>

### 相关资料

[长期产品战略](PRODUCT_STRATEGY.md) · [R15 使用手册](baseline-r15.md) · [市场研究及写作](research.md) · [自选股](watchlist.md) · [助手](assistant.md) · [协作决策记录](datumpact.md) · [指标口径](daily.md) · [工作台](workbench.md)
