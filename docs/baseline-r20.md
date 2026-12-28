# QuantPact 第二十轮本机基线与恢复手册

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

2026-12-24 · [联合验收](phase-acceptance-r20.md) · [使用说明](research.md) · [R19 回退基线](baseline-r19.md)

## 正式版本

两仓本地配套标签为 `baseline/2026-12-24-r20`。QuantPact 应用提交 `ae4f1e4`，联合验收提交 `766ea39`，之后仅补充发布文档。DatumPact 仍为 `a0b4696`。包版本继续为 `0.1.0b1` 和 `0.2.0a2`，用标签和提交识别基线。保留 R19 版本存储、R17 查询机制、六产品及原依赖锁。没有数据迁移、旧稿清理或新增常驻服务。

[本机工作台](http://127.0.0.1:8788/) 使用原项目目录和虚拟环境。若前台停止，可双击 `tools/启动工作台.command`。研究、自选入口及诊断模块均为 `v=20`。已打开的页面请先保留未保存的文字，再刷新并核对当前版本和批次，导出前重新预览、审校。

原登录任务 `local.quantpact.watchlist` 每 900 秒检查，沿用北京时间 16:30、17:30、19:30 时段和先市场后自选的顺序。全市场、自选自动更新保持开启，历史回查关闭。R20 本机汇总默认开启，位于 `~/.local/state/quantpact/observations/`。建立 `~/.config/quantpact/observations.off` 可关闭新增统计。停用不影响备份核对。按[观察安排](roadmap.md)从启用时全市场的最新日 2026-12-23 起，统计后续 10 个实际新增并成功发布的不同观测日。

## 备份与复核

私有目录 `~/.local/backups/quantpact/code-r20/` 保存两仓 Git 包、原提交检查模板、验收证据和完整性清单。`BASELINE.txt` 记录提交、树、依赖锁、快照编号和对应的恢复目录。R19 代码包和数据快照单独保留。新旧快照均不得覆盖当前工作目录。

在正式项目中可先检查代码包和原验收证据。成功时判定为 `pass`。以下命令假定当前仍为 R20。

```sh
B="$HOME/.local/backups/quantpact/code-r20"
(cd "$B" && shasum -a 256 -c SHA256SUMS)
.venv/bin/python tools/r20_gate.py verify --runs "$B/r20-evidence/final"
stamp=$(awk '$1=="snapshot" {print $2}' "$B/BASELINE.txt")
.venv/bin/python tools/local_snapshot.py verify "$stamp"
.venv/bin/python tools/check_local_recovery.py --snapshot "$stamp" --mode coverage
.venv/bin/python tools/check_local_recovery.py --snapshot "$stamp" --mode restore
```

覆盖核对只说明核对时工作目录与快照的关系。刚有新稿时显示变化是正常的，请为最新工作另做备份。恢复检查每次新建私有恢复目录，并从另一份临时副本离线启动和验证页面。旧快照不能替代当前快照的证明。回执位于 `~/.local/state/quantpact/snapshot.json`。回执写入失败时应直接检查清单与命令结果。

代码恢复使用全新的空目录、隔离 HOME 及本机包缓存。按以下步骤检出同级目录，再在恢复出的 QuantPact 仓按锁文件离线建立独立环境，确认提交与树摘要和 `BASELINE.txt` 相符。不要从恢复目录启动正式端口或安装第二份调度。

```sh
tag=baseline/2026-12-24-r20
for repo in datumpact quantpact; do
  git init -q "$repo" &&
  git -C "$repo" fetch "$B/$repo.bundle" "refs/tags/$tag:refs/tags/$tag" &&
  git -C "$repo" switch --detach "$tag" &&
  git -C "$repo" fsck --full || break
done
```

本机副本覆盖已落盘的市场、自选、工作稿、检查点及来源、留题、修订和归档等工作数据。凭据、模型配置、虚拟环境、运行统计、未保存输入及另存文件不在快照中。同盘明文备份无法防范整盘损坏或整机丢失，独立加密介质演练继续暂缓。

## 回退

先保存输入，等待采集、编辑和导出完成。确认调度空闲后暂时卸载当前会话的任务，优雅停止前台。为最新数据另做快照、覆盖核对和隔离恢复，保全 R20 新增的工作、统计和回执。按 [R19 手册](baseline-r19.md)核对两仓 `baseline/2026-12-23-r19`，在隔离目录先确认最新工作可读，再将前台和调度一同切回。R19 无法显示 R20 新增的汇总和恢复证明。禁止用旧快照原位覆盖当前稿件。
