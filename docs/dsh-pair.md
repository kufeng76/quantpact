# DeepSeek Harness 双插件发布、验收与回退规范

自 R31 自主研究入口补齐升级起执行。适用于工作台、`@local/quantpact` 自主研究和 `@local/quantpact-daily` 每日图文。两个对话入口独立，桌面安装、验收和回退按同一版管理。

## 版本与边界

- 同一发行标签、完整 Git 提交、锁文件、Python 包版本和后端代码。两个插件从同一个已校验的插件源码包生成，共用该发行目录的非编辑安装。网页工作台可有单独环境，应用代码和版本应匹配该提交。后续只更新说明或维护工具时记录与发布标签的差异。
- `quantpact-r29-` 是目录前缀，`legacy` 是研究入口构建参数，`quantpact-r28` 是兼容既有会话的预设 ID。模板版本与产品版本分别登记。不能用界面名称、模板号或目录前缀替代运行时核对。
- 自主研究使用 `quantpact mcp`，服务名 `quantpact`。每日图文使用 `quantpact mcp --daily`，服务名 `qpdaily`。维持各自的预设、技能、工具范围、数据授权、研究预算、稿件和反馈。严禁合并权限、自动续授、替用户终审或扩大传播范围。
- 保留上一版两个目录、匹配的研究镜像 ID、校验清单和回退步骤。镜像按执行器源码、依赖锁和运行验证判断，兼容时可复用。已完成的研究保留原环境记录。

## 准备

先核对发布页、附件与 SHA256SUMS。解包到本人控制的长期位置，核对内层清单，禁止注册开发副本。示例在正式仓库运行，`commit` 必须来自已核对的发行标签。R31 原附件没有配套检查脚本，请使用包含本规范的仓库中的 `tools/dsh_pair.py`。后续使用随发行包提供的同版工具。

```sh
set -eu
umask 077
commit="$(git rev-parse 'r31^{commit}')"
root="$HOME/.local/share/quantpact/releases/quantpact-r29-$commit"
checker="$PWD/tools/dsh_pair.py"
test ! -f "$root/tools/dsh_pair.py" || checker="$root/tools/dsh_pair.py"
dsh="/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh"
profile="${DSH_HOME:-$HOME/.dsh}/profiles/desktop"
(cd "$root" && shasum -a 256 -c SHA256SUMS)
# 只在新解包、未运行的目录初始化环境
if [ ! -d "$root/.venv" ]; then
  (cd "$root" && uv sync --locked --python 3.13 --no-dev --extra mcp --no-editable && uv pip check)
fi
"$root/.venv/bin/python" -I "$checker" --commit "$commit" --prepare
```

需要 Python 3.11 以上、uv 及支持 TypeScript 类型剥离的 Node。若日稿使用自定义账号别名，所有检查显式附加同一 `--daily-account`。检查器只构建缺少的目录。它核对内层清单、已安装应用代码、工作目录和两套插件重建结果，不修改已有插件、注册、授权或数据库。R31 的研究预设显示为「QuantPact 自主研究」，仍支持「开始验收」和「复盘」。内层检查不能替代对外部制品来源的确认。

## 必须通过的验收

| 检查 | 放行条件 |
|---|---|
| 干净安装和隔离宿主 | 用独立 HOME、DSH_HOME 和合成数据演练上一版 → 新版 → 上一版 → 新版。每轮各一个服务，实际工具可枚举，不混用两个服务的工具。不得接触真实模型、微信或生产授权 |
| 自主研究 | R31 为 11 个工具、4 项技能。先查状态，核对同批概览、上涨面、成交、板块。验证无授权拒绝、容器隔离、计算预算、复跑和证据一致性，禁止绕过容器 |
| 每日图文 | R31 为 7 个日稿工具。验证既有稿件及版本、素材、回执、权限和偏好。模拟升级和回退均能读回，撤权不失效 |
| 正式切换 | 工作台与双插件版本一致。检查注册、进程路径、原权限和主编审核状态。缺测、失败和工具范围变化须逐项记录，不能把一个入口成功记作整体通过 |

[R32-C 候选](r32-c.md)新增研究工具 plan_research，研究端为 12 个工具、4 项技能，日稿仍为 7 个工具。新增工具限同一生效研究授权下的汇总策划和问题记录，不得执行程序、继承日稿专用授权、转交私人档案或新授预算。核对授权失效、同批重连、原尝试及复跑一致、私有档案保留和降级保护。R31 已交付的 11 项基线不变。

以后调整工具数量和权限前须审查并同步更新基线。工程检查见 `tests/test_r29_delivery.py`、`tests/test_r29_install.py`、`tests/test_mcp_server.py` 和 `tests/test_daily_mcp.py`。任何入口不通过，停止整组交付。保留失败证据及上个可用版本。

## 切换和回退

1. 核对操作对象是桌面 profile。保存工作稿、停止相关写入，按研究与日稿手册处理活动研究、后台动作、在途请求和待确认回执。正常退出宿主，确认进程已停止。备份数据、日稿账本、研究证据、插件注册清单和宿主配置摘要，校验后再切换。
2. 首装只做 add。升级先移除已有两项注册，再同时注册两项。以下为两项均已注册时的升级步骤。此操作分多步完成，过程中不要启动宿主。

```sh
"$dsh" plugin --profile desktop remove @local/quantpact @local/quantpact-daily
"$dsh" plugin --profile desktop add "$root/research-plugin" "$root/plugin" --offline
"$root/.venv/bin/python" -I "$checker" --commit "$commit" --profile "$profile"
```

3. 启动宿主，在新会话逐项验证。检查两进程的实际解释器和命令、数据只读结果、容器可用性、稿件回读以及定时任务和模型设置未意外改变。在交付记录中保存标签、提交、包和模板版本、镜像 ID、摘要、测试、已知限制与回退点。个人配置和实际回执留在本机私有档案。
4. 任一步骤失败，先停用受影响入口并核对实际注册状态，仅移除本轮已注册项。将工作台及两个插件一起回退到上次通过验证的组合，重新执行双入口验收。保留最新账本、研究记录和撤权状态，禁止用旧数据覆盖。旧程序不识别的稿件保留到新版复核。
5. 仅 R31 首次统一时，日稿已使用同提交，核验通过后只补齐研究入口。若这次补齐失败，恢复切换前记录的组合。统一成功后，以 **R31 两个插件** 作为下一版共同回退点。

旧版安装细节分别见研究手册 `docs/delivery-r28.md` 和日稿手册 `docs/delivery-r29.md`。统一版本交付以本规范为准。

## R32-E 开发候选

[研究档案与交接](r32-e.md)把研究端扩至 13 项工具、4 项技能，日稿端扩至 8 项工具。研究端新增 read_research_memory，日稿端新增 daily_research。两者只按成果编号和授权版本回读合成汇总。日稿仅可附加四种追问，不得借此写入研究原件或开通预算。两个构建入口使用同一配置的演练账号别名。正式材料限已核实账号和模型的本机所有者面板。验收另测跨客户端错用、撤权、否决、换批、旧版回退与再升级。R31 正式工具清单不变。
