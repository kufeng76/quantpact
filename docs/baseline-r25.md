# R25 本机部署、升级与回退

2026-12-24 · QuantPact 0.1.0b2.dev25 · [入口](../README.md) · [统一验收](phase-acceptance-r25.md)

## 部署边界

```text
浏览器 → 127.0.0.1:8788 / quantpact quotes
           ├─ 本机行情、研究、问答、写作、复核和归档
           ├─ Ollama 127.0.0.1:11434 或用户主动启用的云模型
           └─ 手动更新 ─┐
macOS 用户定时任务 ────┴→ 同一套采集与检查 → Tushare → 本机数据目录
```

工作台和定时命令使用同一个项目环境。没有新增守护进程。现有 local.quantpact.watchlist 每 900 秒检查一次，沿用北京时间 16:30、17:30、19:30 的时段、先市场后自选的顺序和各自开关。关闭页面服务不影响定时任务。用 `launchctl list local.quantpact.watchlist` 检查任务。仅首次安装时运行 `quantpact quotes-schedule`。不要用 `quotes-update --now` 做只读检查，它会立即刷新自选。

| 位置 | 用途 |
|---|---|
| `~/.local/share/quantpact/` | 市场及历史版本、自选、样本、文稿与归档，沿用原格式与锁 |
| `~/.config/quantpact/` 和系统凭据库 | 行情配置、模型偏好与密钥，单独保全，代码包不含凭据 |
| `~/.local/state/quantpact/` | 调度、统计与备份核对记录 |
| `~/.local/backups/quantpact/` | 私有快照、独立恢复目录与版本代码包 |

工作台按实际返回样本计算，未复权市场 MA20 与七表日频的复权口径各自保留。固定池的双源核对、复权因子核对、六项有理数独立复算由本地模块和测试覆盖。示例数据和固定池结果不可解释为全市场覆盖证明。

## 升级影响

保留 `quotes`、`quotes-update`、`quotes-schedule`、`configure-tushare`、`ingest`、`daily`、`tushare-demo`。移除实验入口 `web`、`trial`、`pilot`、`reconcile`、`demo`、`verify`、`prepare`、`service-check`、`fixed-capture`、`batch-export`、`batch-receipt`。移除 quotes 的 `--compare-port`、`--batch-port`、`--fixed-port`、`--fixed-reference`、`--fixed-receipt`。旧调用将直接报参数错误，日常入口见[使用手册](research.md)。

暂停与 DatumPact 联合迭代。停止发布六个产品、批次交接、REST 对照、MCP 和嵌入式实验宿主。既有缓存、回执、标签、旧仓库和历史文档保留。复现实验或验收旧版请使用相应历史提交与当时的依赖，旧报告中的路径和命令不适用于 R25。

## 开发和发布

新轮次按 [AGENTS.md](../AGENTS.md) 只创建开发和基线两份仓库，旧三份登记仍按原始基线、分支、状态和合入证据检查。正式数据和密钥不进入副本。统一验收后在原分支快进合入，检查清理输出。保留未保存的文字，停止旧页面服务，执行 `uv sync --locked`，重启 `.venv/bin/quantpact quotes --port 8788` 并刷新浏览器。无需迁移正式数据或重装定时任务。

## 备份与复核

在正式仓库中运行，先为要保存的已验收提交创建本地标签。每个版本号和快照只绑定一次。下列示例使用 R25 标签，已有代码包时跳过创建，直接从 BASELINE.txt 读取编号。

```sh
.venv/bin/python tools/local_snapshot.py backup
# 将新快照目录名赋给 stamp 后执行
.venv/bin/python tools/code_snapshot.py baseline/2026-12-24-r25 "$stamp"
```

```sh
B="$HOME/.local/backups/quantpact/code-r25"
(cd "$B" && shasum -a 256 -c SHA256SUMS)
stamp=$(awk '$1=="snapshot" {print $2}' "$B/BASELINE.txt")
.venv/bin/python tools/local_snapshot.py verify "$stamp"
.venv/bin/python tools/check_local_recovery.py --snapshot "$stamp" --mode coverage
.venv/bin/python tools/check_local_recovery.py --snapshot "$stamp" --mode restore
```

coverage 显示 same 表示检查时数据完全相符。后续更新后出现 changed 应先检查差异。restore 在私有新目录还原并启动探测，保留当前工作目录。快照只覆盖清单内的数据，配置、系统密钥、定时任务及旧试验目录应另行保全。

外置盘需挂载在独立的加密物理设备上。将 `volume` 设为已确认的卷挂载点绝对路径，沿用已验证的 `stamp`。恢复目标须为尚不存在的绝对路径，父目录已存在，路径中不能有符号链接，且位于数据目录、备份目录和外置卷之外。下例在本机用户目录下建立恢复副本。

```sh
destination="$HOME/quantpact-restore-$stamp"
.venv/bin/python tools/recovery_drill.py copy --snapshot "$stamp" --volume "$volume"
.venv/bin/python tools/recovery_drill.py restore-check --snapshot "$stamp" --volume "$volume" --destination "$destination"
```

新包有显式单仓标记，旧双仓包须同时核验两仓。缺件、清单不匹配或目标已存在时停止，不得修改旧包规避校验。

## 回退

切换前的工作台使用 `baseline/2026-12-24-r24`，R24 默认 quotes 环境可独立启动。先保存文字、停止页面和写入，保留最新代码与数据，在独立恢复目录校验 code-r24 内的清单与 bundle，克隆该包、检出标签、按原锁安装。先用隔离 HOME 和恢复数据在其他端口验证。核对后在正式路径切回已验证的应用与环境，确认原定时任务指向的命令有效，再启动 8788。代码回退优先沿用现有数据。如需还原数据，先另存最新状态，逐项核对未归档文稿、自选、行情和快照差异，再决定替换范围。不要直接覆盖工作目录。单仓包只支持恢复当时的 QuantPact，重演历史双仓实验还需原配套环境。
