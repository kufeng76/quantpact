# R21 独立部署与验收

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

> 本轮已验收合入，临时副本与数据已清理。下文为当轮记录。重新部署请从[运维手册](services-operations.md)开始，当前适用范围见[联合验收报告](phase-acceptance-r21-r24.md)。

2026-12-24 · 仅限隔离开发环境。基线为 QuantPact R20（1992586）与 DatumPact（a0b4696）。QuantPact 开发包为 0.1.0b2.dev21。DatumPact 沿用 0.2.0a2，无需修改其运行引擎、协议或包版本。

## 这次拆开了什么

日常工作台与收盘任务只依赖 QuantPact 自己的安装包和数据目录。移除了同级源码路径依赖，MCP SDK 移入可选的 lab 环境。日常采集和研究用本机集合比较做覆盖预警。旧的临时宿主、试点审批和协议演练只在明确选择演练命令时启用。

```text
浏览器 → QuantPact quotes → 本机行情、研究和草稿
         QuantPact service-check → REST v1 → 独立 DatumPact Runtime
                                               └─ 已审批产品、只读快照和审计
```

外部指标读入口为 service_reader.py（历史路径 `src/quantpact/service_reader.py`）。它只连回环地址，禁用环境代理及重定向，只能查询已知六个计数产品。请求使用只读身份。检查状态码、产品、版本、列、整数类型和追踪号，失败无数据，不回退到本地猜数。R21 只通过这个独立命令验证固定历史指标。页面仍读取原本地研究批次，未自动将查询结果写入页面、问答或稿件。

## 单独启动

以下为开发验证方式。各自在对应仓库根目录操作。工作台使用私有测试 HOME，不读个人配置。不要在副本注册行情调度。

```sh
uv sync --locked --no-dev
mkdir -p -m 700 var/r21/manual
HOME="$PWD/var/r21/manual" QUANTPACT_OFFLINE=1 .venv/bin/quantpact quotes --port 18788
```

浏览器访问 [开发工作台](http://127.0.0.1:18788/)。全新目录没有行情，这是正常初始状态。终端按 Control+C 停止。正式 R20 使用原来的 8788 端口。

DatumPact 已有受控宿主时，在自己的环境运行以下命令。DPR_HOME 应指向该服务独立管理的工作区。若没有可用宿主，直接使用下文的自动演练。

```sh
uv sync --locked --no-dev
.venv/bin/datumpact-runtime --home "${DPR_HOME:?请指定已部署的工作区}" serve --port 18765
```

消费端只在命令进程中注入 QUANTPACT_DPR_TOKEN。不要将令牌写在命令参数、脚本或仓库里。以下示例要求宿主已对该身份发布并授权历史 WATCH01。

```sh
.venv/bin/quantpact service-check --port 18765 --product market.up_count --day 2026-12-16 --pool-id WATCH01
```

成功返回状态 OK 和整数，退出码 0。业务拒绝或服务不可达返回非成功状态，退出码 1。参数、凭据配置或协议无效时退出码 2。不要将输出拼成多指标同批报告。Studio 的默认演示工作区和临时 --demo 均不能代替这个已部署宿主。

## 从两个制品复验

两组分别在自己仓库中执行相同的打包命令。每组交付一个 wheel 和同目录的 pylock.toml。两组不用共享虚拟环境、源码或凭据。下列方式在 uv 0.11.18、CPython 3.13.12、Apple Silicon 上验证。uv 的 pylock 支持在本版本仍标为实验功能。

```sh
uv build --wheel -o var/r21/dist
uv export --locked --no-dev --no-emit-project --format pylock.toml --no-header -o var/r21/dist/pylock.toml
```

在 QP 开发副本设置 DPR_WHEEL 为已核对的 Runtime 包路径。验证脚本只取两个安装包和各自的依赖清单。下面以本轮开发目录为例。可去掉 --control 参数，在没有旧版源代码的环境只做两服务验证。

```sh
DPR_WHEEL="$PWD/../datumpact/var/r21/dist/datumpact_runtime-0.2.0a2-py3-none-any.whl"
mkdir -p var/r21/tmp
TMPDIR="$PWD/var/r21/tmp" .venv/bin/python tools/verify_services.py \
  var/r21/dist/quantpact-0.1.0b2.dev21-py3-none-any.whl "$DPR_WHEEL" \
  --control "$PWD/../quantpact-control/.venv/bin/quantpact"
```

验证脚本（历史路径 `tools/verify_services.py`）使用临时 HOME、独立进程、随机回环端口和合成数据。由测试管理端将固定快照复制到 DP 私有目录，校验摘要并设为只读。只对内置 WATCH01 进行模拟试跑、审批、激活。两次启动 DP 使用同一份隔离目录，验证跨进程持久性。退出后关闭服务并清理临时工作区。运行时无需访问行情商、模型或正式用户目录。

## 验收结果

| 检查 | 本轮结果 |
|---|---|
| 独立安装 | QP 环境不含 dpr、mcp，DP 环境不含 quantpact。两侧全新安装及替换环境均通过依赖检查 |
| 历史计数 | WATCH01 在 2026-12-16 返回 2，在 12-15 返回 0。缺清单返回 NOT_READY |
| 错误与停机 | 跨池 FORBIDDEN，错误身份 UNAUTHENTICATED，停机 SOURCE_UNAVAILABLE。均无 data |
| DP 替换 | QP 继续打开历史和自选、保存草稿。新 DP 环境启动后原审批与快照可用，无需再次导入 |
| QP 替换 | DP 保持运行。QP 服务停止时仍可单独查询。新安装的 QP 恢复草稿 |
| 回退 | R20 生成第 1 版草稿，R21 读取并在 DP 停机时保存第 2 版，R20 可读回第 2 版 |
| 成员覆盖 | 以三个代号、每侧 0 至 4 个元素穷举 14,641 对，五项计数与精确一致标志均与旧函数相符 |
| QP 日常环境 | 干净源码安装运行 659 项，全部通过。109 项依赖可选的演练环境 |
| QP 演练环境 | 767 项全量通过。随后增加的成员对照测试单独通过，四组合成样本各六项 REST/MCP 对照通过 |
| 数契回归 | 267 项测试、6 个双协议场景、9 项独立安装测试及 Studio 已安装客户端复验通过 |

QP 单独验收（历史路径 `tools/acceptance.py`）在新目录只复制 QP 的源码、资源、测试和锁文件。默认跳过需要嵌入宿主的联调项。提供 wheel 后启用 lab 并要求 Runtime 已安装。

```sh
.venv/bin/python tools/acceptance.py
.venv/bin/python tools/acceptance.py --runtime-wheel "$DPR_WHEEL"
```

## 适用边界

- R21 随后已验收合入，未更新定时任务、业务数据、令牌或已发布产品。日常体验沿用 R20。演练验证了同版 DP 重装，未验证两个不同 DP 版本之间的升级。
- 单用户开发副本通过目录、环境与进程分开。需要不同人员之间的操作系统权限隔离时，应另行配置系统账号和文件权限。
- 旧版 web、trial、prepare、verify、demo、pilot、reconcile 属于可选演练环境。旧 ZIP 构建工具仍需要数契源码做归档比对。它不参与本次日常安装。
- 后续再做历史指标后台对照、正式授权与审批、可信批次切换、当日收盘和真实清单验收。未改日期限制，未将目录覆盖预警解释为完整交付证明。
