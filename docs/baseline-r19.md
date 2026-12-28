# QuantPact 第十九轮本机基线与恢复手册

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

2026-12-23 · [联合验收](phase-acceptance-r19.md) · [日常操作](research.md) · [R18 回退基线](baseline-r18.md)

## 版本与日常启动

QuantPact 和 DatumPact 本地配套标签为 `baseline/2026-12-23-r19`。应用沿用包版本 `0.1.0b1`，运行时沿用 `0.2.0a2` 和提交 `a0b4696`。请以标签、提交和树摘要识别正式版本。前台和调度共用原 QuantPact 项目及虚拟环境。独立开发副本保留用于复核，勿从中另起正式服务。

本轮验收代码为 `5482b67`，验收记录提交为 `4eb9968`，之后仅补充发布文档。自选刷新增加跨窗口重叠日期核对和独立采集锁，编辑成功后旧采集结果作废。导出分析移到写锁外，最终仍在锁内核对批次、稿件与审校依据。沿用 R17 查询机制、R18 产品及依赖锁。研究与自选入口脚本使用 `v=19`。

打开[统一工作台](http://127.0.0.1:8788/)。前台停止时双击 `tools/启动工作台.command`。先复制未保存的文字再刷新旧页面，核对批次、稿件与版本，重新预览、审校。无需迁移数据或重设开关。

原登录任务 `local.quantpact.watchlist` 每 900 秒检查，沿用北京时间 16:30、17:30、19:30 时段。保留两路开关与历史回查设置。临近更新时段重新加载调度可能立即触发任务。

## 本机备份

私有目录 `~/.local/backups/quantpact/code-r19/` 内的 `BASELINE.txt` 记录两个仓库的提交、树、依赖锁摘要、工作数据快照编号及隔离恢复目录。数据快照按编号另存。代码包不包含虚拟环境。保留 R18 代码包与数据副本，勿覆盖。代码包另附 `r19-evidence/`，保存合成对照、并发回放、判定、测试和浏览器验收记录。其他临时运行记录留在独立开发副本。备份覆盖已落盘的市场、自选、稿件、留题、修订证据及归档。凭据、模型配置、未保存输入和另存的下载文件不在其中。

本轮已确认将独立加密介质演练暂缓。此处为同盘、明文本机副本，磁盘损坏或整机丢失可能同时失去原件和副本。摘要用于核对完整性。请妥善保管本机账户和备份。

在正式项目目录复核并恢复到新的隔离目录，可执行以下命令。

```sh
B="$HOME/.local/backups/quantpact/code-r19"
(cd "$B" && shasum -a 256 -c SHA256SUMS)
stamp=$(awk '$1 == "snapshot" {print $2}' "$B/BASELINE.txt")
.venv/bin/python tools/local_snapshot.py verify "$stamp"
.venv/bin/python tools/local_snapshot.py restore "$stamp"
```

恢复两个代码仓库时使用全新的空目录和隔离 HOME。使用本机已核验的包，按以下顺序检出同级目录。

```sh
tag=baseline/2026-12-23-r19
for repo in datumpact quantpact; do
  git init -q "$repo" &&
  git -C "$repo" fetch "$B/$repo.bundle" "refs/tags/$tag:refs/tags/$tag" &&
  git -C "$repo" switch --detach "$tag" &&
  git -C "$repo" fsck --full || break
done
```

核对提交、树和锁文件后，按首装步骤创建独立环境。只在隔离 HOME、关闭外呼的条件下验证恢复数据、日期、批次、开关、留题及稿件。不可注册第二份调度或覆盖原目录。历史评测辅助材料与本机提交检查模板的用途见 [R15 手册](baseline-r15.md#代码回退与隐私)。

## 复核本轮判定

在已检出标签的 QuantPact 项目及锁定环境中复核合成记录。

```sh
.venv/bin/python tools/benchmark_r19.py verify --runs "$HOME/.local/backups/quantpact/code-r19/r19-evidence/final"
```

预期退出码为 0，JSON 字段 `decision` 为 `pass`。重新测量请按[第十九轮报告](phase-acceptance-r19.md)使用原验收提交。

## 停写及回退

先保留浏览器未保存的输入，等待采集、保存、导出完成。确认定时任务空闲，临时卸载本次登录会话的任务，优雅停止前台。检查端口及写锁空闲。使用 R19 工具为最新工作目录单独做快照、校验并隔离恢复。

若需回退，用配套 R18 标签与升级前快照在新目录复核。R18 可读取新增可选字段，但缺少历史缺日保护。暂停自选自动写入并核对待核记录。保留全部 R19 工作目录、检查点及新稿，先核对升级后新增的内容，避免旧版写入含新证据的目录。确认数据兼容并保全增量后，再将前台与调度一起切回。不得用旧快照原位覆盖工作稿。
