# R29 人工终审版交付与回退

**适用范围**　以下保留 R29 至 R31 首次发布时的安装记录。当前两个入口统一按双插件规范（同目录的 dsh-pair.md）交付，原日稿授权、回执与停写要求继续适用。

**2026-12-27 作者有条件验收。** 本机桌面安装采用独立的 `@local/quantpact-daily`，保留原 `@local/quantpact`、8788 工作台和行情更新。见[作者使用指南](daily-r29.md)。实测自动选题 AUTO 通过，固定题 3 篇通过，3 篇失败，14 篇未测，未满足全自动目标。后台自动准备、真实微信账号、发表与真实数据许可不在本次验收范围。

R30 和 R31 沿用本插件交付格式。升级与降级以公开 r29 为对照，见[当前检查流程](quality-r30.md)。

## 桌面端安装

从已提交的正式仓库运行 `python3 tools/package_r29.py --output "$HOME/.local/share/quantpact/releases"`。进入新输出的版本目录，按下文校验清单、同步锁定环境并构建 daily 插件。只在保留的版本目录中运行。先核对桌面 profile 和已有本机 daily 状态，保留旧插件注册信息，退出正在写入的宿主。使用应用自带 CLI 执行 `"$DSH" plugin --profile desktop add "$PLUGIN" --offline`。重开桌面，核实两个预设、模型和合成演练模式。新会话使用「QuantPact 每日图文」。首次使用不代填许可，不启用后台和微信。

如需移除，仅在停止日稿并核对待处理回执后退出桌面，执行 `"$DSH" plugin --profile desktop remove @local/quantpact-daily`，重开后核对 R28 入口。保留原安装和本机稿件。已有正式日稿的情况还须遵循下方停写、备份与核对步骤。下方 Web 配置仅供隔离演练，不与桌面同时运行。

## 自动化验收历史

| 目标 | 已观察到 | 仍未通过 |
|---|---|---|
| L1 一句话获得可读、可改、可导出的图文 | 隔离 DSH Web、合成行情和脚本模型显示全文与四图，可改稿和恢复。渲染器生成离线 HTML、Markdown 和读者 ZIP | 首轮 qwen3.8:27b 固定题 0/20 达标，13 篇阻断，7 篇仅私人预览。按段反馈后复验 0/20，14 篇阻断，6 篇仅私人预览。会话内直接导出与真实作者评阅待验 |
| L2 数据到齐后自动准备 | 关闭浏览器、保留 Web 服务、已绑定会话和脚本模型时，合成批次触发一次写作和审校 | 桌面常驻、实际模型、稳定目录和真实交易日连续运行均待验 |
| L3 本人确认一次后存入微信草稿箱 | 本机模拟一次建稿、回读与不确定时停止 | 尚无获准真实账号的两次不同版本草稿、回读和手机核对。没有发表功能 |

以上三级均未获作者签收。仅有模拟成绩不能推进部署。下列做法供后续获准的本机候选复建及试用，当前不改正式数据、模型或账号。

## 交付前复建

在已登记开发副本根目录中操作。先从已按锁文件备齐依赖的环境取得 uv 缓存和解释器目录，再隔离 HOME。若已切换 HOME，请将 UV_CACHE_DIR 和 UV_PYTHON_INSTALL_DIR 分别设为原先预置缓存和 Python 安装目录的绝对路径。离线缓存缺包会中止演练。核实源码已提交、工作区干净。指定隔离测试所用的已安装 CLI 后，测试还会核对 Web profile 注册与卸载。开发副本会在合入后自动清理，不能作为安装路径。

```sh
set -eu
test -z "$(git status --porcelain)"
export UV_CACHE_DIR="$(uv cache dir)" UV_PYTHON_INSTALL_DIR="$(uv python dir)"
test -d "$UV_CACHE_DIR"
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
mkdir -p var/home var/dsh var/tmp
unset TUSHARE_TOKEN TUSHARE_PRO_TOKEN OPENAI_API_KEY DEEPSEEK_API_KEY
export HOME="$PWD/var/home" DSH_HOME="$PWD/var/dsh" TMPDIR="$PWD/var/tmp"
export PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring PATH="$PWD/.venv/bin:$PATH"
export QUANTPACT_DSH_CLI="/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh"
test -x "$QUANTPACT_DSH_CLI"
python -m pytest -q tests/test_r29_delivery.py
python tools/package_r29.py --output var/release
cd "var/release/quantpact-r29-$(git rev-parse HEAD)"
shasum -a 256 -c SHA256SUMS
shasum -a 256 SHA256SUMS
```

保存完整提交号和清单的 SHA-256，另由交付人核对。包是一个包含源码、插件模板、构建工具、合成样例、使用手册和依赖锁的目录。同一提交重复生成时用新的输出父目录，不覆盖已有候选。版本以完整提交号为准，公开 r29 的 Python 版本为 `0.1.0b2.dev29`，R30 为 `0.1.0b2.dev30`，R31 为 `0.1.0b2.dev31`，插件版本 `0.1.0-r29.2`。不携带 Python 环境、预构建插件、模型、行情、密钥、启用状态或 R28 自主研究镜像。只交接清单内文件和清单本身，不复制开发目录、隐藏运行文件或个人配置。

## 获准后在独立目录安装

以下演示针对 macOS arm64、Python 3.13、uv、支持 stripTypeScriptTypes 的 Node（实测 v22.22.3）和 DSH 0.3.0-rc.5 Web。先用新的长期目录存放候选，例如应用数据根下 `releases/quantpact-r29-完整提交号`。先核对外部记录的清单摘要，再验每个文件。目录中如有额外文件、符号链接或校验失败，请停止。确认 uv 离线缓存已备齐，缺依赖时由安装者按锁文件准备。

从新目录运行，使用独立终端，不激活其他项目环境。首次安装才执行 add。保留这个目录、下面生成的环境和插件。若位置改变，从已校验的源码重建。

```sh
set -eu
umask 077
shasum -a 256 -c SHA256SUMS
uv sync --offline --locked --python 3.13 --no-dev --extra mcp --no-editable
uv pip check
PLUGIN="$PWD/plugin"
.venv/bin/python -I tools/build_dsh_plugin.py --mode daily "$PLUGIN"
DSH="/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh"
BASE="$HOME/.local/share/quantpact"
export DSH_HOME="$BASE/dsh-r29"
export DSH_PERMISSION_MODE=read-only
mkdir -p "$DSH_HOME" "$BASE/r29-workspace"
"$DSH" plugin --profile web add "$PLUGIN" --offline
"$DSH" web --dump-config
```

- 仅在新建的专用 DSH_HOME 操作。重开终端后，重设 DSH、BASE、DSH_HOME 和只读模式，核对路径再操作。确认没有遗留指向测试目录的 QUANTPACT_DAILY_ROOT。默认私有目录为 `~/.local/share/quantpact/daily/`，与同一用户下的所有 R29 安装共享。若已存在，先按升级流程处理。不要启动两个宿主。
- 检查专用 profile 只有一个 `quantpact-daily-host` 和一个 `qpdaily`，解释器来自新目录。预设 `quantpact-daily` 只允许七个日稿工具，关闭通用文件、终端、外网工具、委派和调度。首次启动前，准备仅含工作区设置的 `$DSH_HOME/workspace.yml`，将下例的占位文字替换成前面创建的独立工作目录的绝对路径。只改 HOME 不能隔离宿主文档目录。

```yaml
- id: workspace-controller
  config:
    documentsDirectory: '独立工作目录的绝对路径'
```

```sh
cd "$BASE/r29-workspace"
"$DSH" web --patch "$DSH_HOME/workspace.yml" --host 127.0.0.1 --port 0
```

在该 Web 端确认只读、专用预设与获准模型。不要继承用户日常模型或打开含私人文件的工作区。先运行合成演练。真实材料需按[指南](daily-r29.md)逐项核实许可。只读取已有采集器成功发布的市场批次，不安装行情任务。若要休市稿，安装者根据已经核实的沪深交易所交易日历，在私有目录维护仅本人可读写的 `calendar.json`（0600），键为上海日期，值为 `OPEN` 或 `CLOSED`，覆盖最新观测之后的每一天。系统不会替作者获取或推断日历。

## 账号与回执

仅在另行获准的稳定安装中，由账号所有者核实平台草稿、素材权限、出口 IP 和额度。先切回手动、检查正式模式且未暂停，确认没有本机模拟绑定。从对应的版本根目录在本人交互终端执行 `.venv/bin/python -I -m quantpact.wechat_drafts configure`。输入构建时的别名（默认 author），核对并复输 AppID，仅在隐藏输入提示下提供凭据。重绑会替换该别名的钥匙串条目。不得写进命令、环境、聊天或文件。凭据保存在原生钥匙串的 QuantPact.Daily.WeChat，私有目录只保留通道配置。绑定不会授予数据用途或发送草稿。

开发替身使用单独的 mock-draft.json，正式绑定使用 wechat-draft.json。两者不能并存，演练模式不开放确认。作者须在会话顶部核对版本、账号和声明后本人点击。超时或回读不符时保留本机意图，先查平台。若有已知编号，只核对该编号，不补发。没有编号时保留待核对状态，不猜号、不重装绕过、不重复建稿。平台已收的素材和稿件不会随本机回退撤销。

## 暂停、备份、回退与卸载

1. **停写。** 在「每日图文」切回手动并暂停后续动作，逐项撤销许可，尤其是后台、模型和草稿。切回合成演练并确认仍暂停。仅暂停会保留授权。等待在途操作结束，留存待核对回执。退出专用 DSH 服务，确认写入进程已停止。
2. **备份。** 私有目录按 0700、文件按 0600 管理。在本人控制的加密位置保存整个已停止的 daily 目录和校验记录，含 jobs.sqlite3、存在的日志与辅助文件、editions、私人清单及渠道回执。配置、账号标识、日历和个人偏好视为私密。专用 DSH 会话按宿主流程另备份。密钥仅在钥匙串管理。备份不放在源码树、交付包或研发副本里。
3. **切换。** 在同一专用 DSH_HOME 用 `"$DSH" plugin --profile web remove @local/quantpact-daily` 卸载旧注册，核对 dump-config 中该服务消失。升级时安装另一目录重建的插件，回退时只重新注册保留的上一版本插件。均用前述 add 命令并核实路径。保留最新账本和所有新旧稿，不回灌旧权限或绑定。不要同时运行两版。先确认仍暂停、无任何用途许可和自动绑定，写作偏好与原来一致。仅在「合成演练」下点「恢复后续动作」，从「版本记录」核查升级前后两版样刊的正文、封面和内图，再点「暂停后续动作」。核对完成后另行决定是否逐项重新授权。
4. **不能兼容时。** 停止 R29，保持新版数据和备份原样，切回原 R28 或 8788 工作台继续原流程。R28 不负责打开 R29 账本。正式旧稿仍受授权、绝对路径、行情摘要及内容核验约束。不能承诺跨所有版本直接打开。
5. **灾后恢复。** 先封存当前目录，离线核对备份和版本。使用匹配代码，在原绝对位置以空目标恢复已核实的最新完整账本和版本目录，避免部分覆盖。隔离旧 operator.json、两类账号绑定和自动配置，不激活旧权限。首次启动保持「合成演练」，立即暂停后续动作，先确认没有用途许可和自动绑定。在「设置 → 每日图文 → 写作偏好」单独恢复栏目、图表主题、禁用词等原有偏好并保存。核验旧稿必须使用当时的主题，不能直接放回旧 operator.json。按第 3 步仅恢复合成演练、核对两版后重新暂停。另由本人核对平台既有稿件。若缺少更新的本机回执、无法排除重复或无法核验，保持停写，交作者核对。不得混拼两套 SQLite 数据或用旧快照覆盖新稿。
6. **彻底停用。** 完成停写、备份和卸载注册，重开专用 profile 检查日稿入口消失。账号所有者按需在钥匙串访问中移除对应别名的条目，停用绑定。经确认再移除不再需要的 R29 程序目录。保留 R28、市场调度、稿件、回执和备份，不操作外部稿件。

## 作者独立验收单

目前均未填报。只有质量问题解决、目标环境和数据用途获准后才启动。固定同一台机器、模型、权限和候选。每个自然日都记，包括停稿、休市和人工接管。每日一行，真实材料留在本人环境。

| 日期与场景 | 等待时间 / 审改时间 | 版号、改动与接管次数 | 采用、小改、重写或弃用 | 问题、回执及本人结论 |
|---|---|---|---|---|
| 待填写 |  |  |  |  |

- [ ] 同批二十例至少十八例无需人工修补，另十例异常全部正确。失败算超时，预览 P90 不超十五分钟，改稿 P90 不超九十秒。
- [ ] 十对匿名独立评阅，至少八篇达 85 分，低于 75 分须整改重测。按事实与口径 30、选题 20、反例与深度 20、语言 15、图文 15 打分。记录最想删的段落和最有用的图。
- [ ] 连续五个合格交易日加两个休市场景。至少四个交易日无需重写，审阅与修改中位数不超五分钟。记录手动一句、后台零发起和作者一次确认是否成立。
- [ ] 检查 320、375、430 宽度和两种封面裁切。至少两个不同版本在获准账号真实建稿并回读，实机核对摘要、首中末段、图片、图注、次序。另测重复确认和超时。
- [ ] 关键数值、方向、分母、单位、日期、混批、泄密、越权与重复建稿零容忍。异常立即停用。全自动目标仍按 L1、L2、L3 分别签收。

**问题到验收。** 只带回匿名场景、版本、阶段、用时、期望与实际差异及结论，不提供原始行情、账号、凭据、正文或截图。将失败改写成合成回归用例，先复现再修复，同版重跑定向及双副本回归，复核后由作者重验。留存失败和复验两份记录，通过的提交号与清单摘要一起登记，不能沿用上一版签字。
