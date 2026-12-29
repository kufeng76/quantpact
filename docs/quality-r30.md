# R30 开源质量保障

适用范围为 GitHub 的 main 分支。首个公开对照是 [r29](https://github.com/kufeng76/quantpact/tree/r29) 的 `9a0b34d`。日稿仍由作者终审。早期私有提交、真实稿件、账号、付费模型和个人目录都不是公开回归的输入。

## 公开检查

[Quality 工作流](../.github/workflows/quality.yml)使用只读仓库权限，在 GitHub 托管环境运行。首次安装要下载锁定的依赖，研究执行还要下载基础镜像和校验过的依赖包。测试仅使用合成数据或项目内已公开的测试材料。

| 作业 | 环境 | 检查内容 |
| --- | --- | --- |
| distribution | Ubuntu，Python 3.11，Node 24 | Ruff、前端和插件测试、干净安装、基础命令 |
| research | Ubuntu，Python 3.13，Docker | 隔离研究执行、计算预算、结果复验和 MCP |
| daily | Ubuntu 或 macOS，Python 3.13，Node 24 | 日稿、审校、制图、编辑与历史版本 |
| workspace | Ubuntu 或 macOS，Python 3.13，Node 24 | 其余 Python 测试，含工作台、并发统计、备份恢复与升级降级 |

daily 和 workspace 两组覆盖 Python 用例清单。分支推送及 PR 在 Ubuntu 安装 Noto CJK 并验证中文渲染所需字体，避免日常检查依赖 macOS 队列。推送标签或在 Actions 手动运行 Quality 时，这两组改用 macOS 15。它们跳过需要镜像的容器用例，由 Linux 的 research 作业单独执行。托管环境没有 DeepSeek Harness 桌面应用，插件编译与模拟宿主仍运行。实际 CLI 的注册和卸载需要本机复验。多组可能重复执行同一用例，统计全量时以唯一用例为准。

MCP 测试先等待初始化响应，再发就绪通知并查询工具。收到工具列表后关闭标准输入，检查进程干净退出，再重新连接。提前关闭输入可能导致 SDK 取消未完成的请求。新环境首次导入允许等待 60 秒，工具查询和关闭各限 15 秒，均为测试时限。

## 在本机复验

请使用独立的工作目录。首次同步后在同一终端执行以下命令。若已经给 uv 设置缓存或解释器目录，保留它们。普通贡献者可跳过两个可选步骤。

```sh
uv sync --locked --python 3.13 --extra mcp
uv pip check
uvx ruff@0.17.8 check

# 可选，启动本机 Docker 后构建研究镜像
sh tools/build_research_image.sh
export QUANTPACT_TEST_IMAGE="$(cat var/research-image)"

# 可选，指定已安装的 DeepSeek Harness CLI
export QUANTPACT_DSH_CLI="/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh"
```

用子 shell 隔离用户目录，以免影响当前终端。测试目录位于忽略提交的 var 下。使用装有中文字体的 macOS 或在 Linux 安装 Noto CJK。没有准备某个可选环境时，不要设置相应的变量。

```sh
(
  set -eu
  export UV_CACHE_DIR="$(uv cache dir)" UV_PYTHON_INSTALL_DIR="$(uv python dir)"
  mkdir -p var
  run="$(mktemp -d "$PWD/var/check.XXXXXXXX")"
  mkdir -m 700 "$run/home" "$run/tmp" "$run/dsh"
  export HOME="$run/home" TMPDIR="$run/tmp" DSH_HOME="$run/dsh"
  export PATH="$PWD/.venv/bin:$PATH" PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
  unset TUSHARE_TOKEN TUSHARE_PRO_TOKEN OPENAI_API_KEY DEEPSEEK_API_KEY QUANTPACT_LLM_CONFIG
  python -m pytest -q -rs --junitxml="$run/tests.xml" tests
  node --test tests/*.test.mjs plugins/deepseek-harness/quantpact/ui/*.test.mjs
  git diff --check
)
```

## 发行与兼容

1. Python 发行包和 Harness 源码包范围不同。运行 `uv build` 会先产出源码发行包，再从中构建 wheel。测试核对源码包文件清单、wheel 中的应用资源和许可，在只装运行依赖的独立环境安装 wheel，然后从仓库外比对内置合成样例与显式输入的日频输出。
2. [插件交付测试](../tests/test_r29_delivery.py)从提交的 HEAD 生成两份可比对的交付包。升级测试从公开 r29 提取旧程序，旧版生成稿件和合成许可，撤权暂停后升级，修改并保存新版，再用旧程序回读两版。核对作业身份、偏好、权限和文件摘要。缺少历史时明示跳过，发布验收必须先补齐公开历史并实际通过。
3. 可单独运行 `python -m pytest -q -rs tests/test_distribution.py tests/test_r29_delivery.py`。在激活的开发环境中运行，先提交候选。因使用离线安装，若锁文件发生变化，需要提前分别缓存两版依赖。发行包测试不会上传软件或更改桌面注册。
4. 按[双插件规范](dsh-pair.md)验证自主研究和每日图文共用同版后端。隔离宿主演练覆盖双入口注册、回退和再次升级，混装须拒绝。正式切换时核对两个实际进程和工作台。
5. 发布前核对完整提交、版本和文件摘要。源码目录名中的 r29 表示当前插件交付格式，候选由完整提交号区分。GitHub 源码包、Python 包和本机渲染的插件不能互换。已渲染插件含本机路径，不应公开上传。

## 回归材料与边界

[合成反例](../tests/test_public_regressions.py)覆盖方向与样本范围、问句中的错误前提、总额与均额混用、历史不足、跨段重复以及合理的反问和反驳。使用独立复算的事实，逐日名单和共同名单可以得到不同方向。仅对语义明确的句子提出异议，复杂指代和修辞仍需作者核对。合成测试不能推算真实成稿通过率。

本机维护者可在已登记且干净的开发与对照仓运行 `python -m evaluations.r29.regression`。两侧先按各自锁文件安装环境，设置上述四个 UV 和 QUANTPACT 环境变量。程序从本轮登记读取基线并验证两侧身份，用同一比较器核对 24 个交易日的标准查询和工具目录。它还会在两侧执行完整测试与基准，耗时较长。旧版质量评测中的真实模型入口保留原有授权限制，不属于公开测试或自动化发布流程。

## 本机验收记录

2026-12-28，在 macOS arm64、Python 3.13 和隔离测试目录复验。全量清单按用例身份与三份 JUnit 报告逐项核对。日稿 1,711 项、其余基础与研究 889 项、R29 交付及评测 153 项，共 2,753 项，无重复、跳过或失败。前端与插件 43 项 Node 测试通过。已覆盖真实 Docker 研究容器、本机 CLI 隔离注册、插件重建和公开 r29 升降级。未连接真实行情、模型或微信。

另用 Python 3.11 验证发行包与命令行 6 项。移除手工设置的 uv 缓存变量后，离线交付测试仍通过。对照仓和开发仓的 24 个合成交易日返回一致，工具目录一致。Ruff、依赖锁、工作流语法与 135 个 Python 模块的循环依赖检查通过。这些为本机结果，云端各平台执行情况见 [GitHub Actions](https://github.com/kufeng76/quantpact/actions/workflows/quality.yml)。

### 首轮 CI 后的复验

Linux 暴露出 MCP 测试提前关闭输入的竞态。调整时序后，本机 Docker 与 MCP 组 61 项全通过。并行复验另发现高负载下 SDK 冷启动会耗尽传输测试的请求时限，以及统计短时等锁失败。离线传输测试单独加载 SDK，生产请求时限不变。统计写入调整与压力结果见[存储验收](observations-storage.md#r30-高负载复验)。

按同一份用例清单复查，日稿与 R29 组通过，重新执行完整基础与研究组 889 项通过。三份通过报告共 2,753 项，与重新收集的清单一一匹配。另复测模型传输、发行包和插件交付 22 项，Node 43 项通过。GitHub 首次运行中 macOS 日稿作业未分配到执行器，后续分支检查采用上表所列的 Ubuntu 全量路径。

### Linux 测试环境兼容性

Ubuntu 首次全量运行还暴露了两处测试环境差异。离线模拟宿主只在读取请求时将对端重置视为断开，支持客户端留下迟到响应后关闭套接字。超时分类、请求数和停止后续任务的断言不变。插件预览和回执测试直接使用用例临时目录，支持父进程未设置 `TMPDIR` 的环境。

本机断网 Linux 容器复现了原有连接重置，修正后连续 100 次迟到响应均只发出一个请求。引用模拟宿主的 10 个测试文件共 157 项通过。移除父进程 `TMPDIR` 后，插件确认流程所在文件的 10 项测试通过。
