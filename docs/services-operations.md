# 两个独立服务的本机运维手册

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

适用 [R24 基线](baseline-r24.md)。[联合验收结论](phase-acceptance-r21-r24.md)记录了已执行范围。本手册不依赖已清理的开发副本。日常使用维持原启动方式。复验从第 1 节开始，仅用合成数据时做到第 2 节即可。

## 1. 分别构建和安装

每个团队从自己的验收提交构建 wheel 和对应依赖清单。以下为同机双仓演示，使用新建的私有临时目录，命令在 QuantPact 根目录执行。若只运行前三段，结束后从构建输出确认 RUN 路径。独立机器上只需分别构建对应仓库并按相同目录结构交付两个制品目录。使用带 SQLite deserialize 的 CPython 3.13 和 uv。建议将前三段依次放入同一个 Bash 脚本。若在隔离 HOME 中运行，先将 UV_PYTHON 设为该解释器的绝对路径。

```sh
set -e
umask 077
RUN=$(mktemp -d "${TMPDIR:-/tmp}/qp-check.XXXXXXXX")
export RUN
mkdir -p "$RUN/home" "$RUN/tmp"
for name in datumpact quantpact; do
  (
    set -e
    cd "../$name"
    uv lock --check
    uv build --wheel -o "$RUN/$name"
    uv export --locked --no-dev --no-emit-project --format pylock.toml --no-header --quiet -o "$RUN/$name/pylock.toml"
    shasum -a 256 "$RUN/$name/"*.whl
  )
done
```

两边都成功后逐项核对[验收清单](contracts/r24-services.json)。相同版本号可能对应不同内容。摘要不同先核对提交、打包环境与变更记录，不能沿用旧验收结论。以下安装不会替换正在运行的虚拟环境。

```sh
for name in datumpact quantpact; do
  (
    set -e
    uv venv --python "${UV_PYTHON:-3.13}" "$RUN/$name-env"
    py="$RUN/$name-env/bin/python"
    uv pip sync --python "$py" "$RUN/$name/pylock.toml"
    uv pip install --python "$py" --no-index --no-deps "$RUN/$name/"*.whl
    uv pip check --python "$py"
  )
done
QP="$RUN/quantpact-env/bin/quantpact"
DP="$RUN/datumpact-env/bin/datumpact-runtime"
PY="$RUN/datumpact-env/bin/python"
APP="$RUN/quantpact/quantpact-0.1.0b2.dev24-py3-none-any.whl"
DPR="$RUN/datumpact/datumpact_runtime-0.2.0a2-py3-none-any.whl"
```

## 2. 无凭据复验

以下脚本自行在临时目录创建独立环境、模拟审批、使用随机回环端口，结束时关闭服务。每条命令应返回退出码 0。第一条查独立安装与重装，第二条查单项对照和故障，第三条查批次切换与并发。脚本使用安装包旁的 pylock.toml。

```sh
(
  set -e
  unset TUSHARE_TOKEN DPR_TOKEN QUANTPACT_DPR_TOKEN
  export TMPDIR="$RUN/tmp" QUANTPACT_OFFLINE=1
  for check in services history batches; do
    "$RUN/quantpact-env/bin/python" "tools/verify_$check.py" "$APP" "$DPR"
  done
)
```

需要交互预览时单独运行 `TMPDIR="$RUN/tmp" "$RUN/quantpact-env/bin/python" tools/verify_batches.py "$APP" "$DPR" --preview`，按终端地址访问，回车退出。旧的预览端口已经关闭。复验后确认两个临时进程均已停止，再清理本次 RUN 目录。长期宿主、私有回执及正式备份须放在临时目录之外。

## 3. 在已审批的宿主部署

1. 先确定用途。v1、WATCH01 v2、PILOT20 v2 分别使用独立宿主。由数契管理员在专用 HOST 中配置 host.json、只读试跑库、表白名单、身份和已审核计划。参见数契仓库 `docs/batches.md` 及应用侧[六项清单](contracts/r24-services.json)。只在测试环境使用验收脚本的模拟审批。
2. 单独审核每个产品的五文件制品、版本、输入与输出、来源和反例。按 `import` → `trial` → `approve` → `activate` 顺序操作。试跑参数含 day 和 pool_id，按独立预期核对。管理员试跑凭据由本机注入 DPR_TOKEN。六项就绪后才发布历史批次。不要把管理身份给 Web 进程。
3. QP 提供完整交付目录 INBOX。首次真实历史采集或重新生成私有依据请参照 [R24 采集说明](r24-fixed.md)。早期副本的原始数据已清理，无法从报告还原。只向管理员交付 batch.json 和 snapshot.sqlite。保留本机 reference、输入摘要及相应修订记录。
4. 以下变量均指向管理员确认的路径。ACK 是本次新建的私有回执文件，不能覆盖旧回执。用 status 核对当前激活标识，尤其在重复投递后。只有退出码为 0、回执验证通过且 pin 对应当前激活时，才交给新的消费进程。

```sh
"$PY" -m dpr.cli.batches --home "$HOST" publish "$INBOX" > "$ACK" &&
  "$QP" batch-receipt "$INBOX" "$ACK" &&
  "$PY" -m dpr.cli.batches --home "$HOST" status
```

5. 在独立终端先启动数契，再启动所选工作台。各终端使用第 1 节的绝对路径或重新定义变量。只给工作台注入最小范围的 QUANTPACT_DPR_TOKEN。以下以已审批的真实历史窗口为例，REF 是 QP 侧匹配的 reference 文件。先验证测试实例，不占用日常 8788。

```sh
"$DP" --home "$HOST" serve --port 18765
```

```sh
HOME="$RUN/home" QUANTPACT_OFFLINE=1 "$QP" quotes --port 18788 \
  --fixed-port 18765 --fixed-reference "$REF" --fixed-receipt "$ACK"
```

进入[隔离数据中心](http://127.0.0.1:18788/#data)核对池名、日期、激活代次、输入摘要、追踪及重查结果。真实窗口应看到 20 日 × 6 项。若要改用合成 v2 或合成 v1，切换到对应宿主，并把三个 fixed 参数分别换成 `--batch-port 18765` 或 `--compare-port 18765`。停机先关消费测试进程，再关本次专用的 DP 进程。正式共享服务由所属团队管理。

## 4. 升级和回退

| 变更 | 切换前 | 失败时 |
|---|---|---|
| QP 工作台 | 在新环境安装，先用原 DP 验证兼容模式、草稿恢复和对照。保存旧启动配置 | 恢复旧应用和原配置。紧急退出对照时去除全部对照选项并重启，受影响的服务结论保持不可用 |
| DP 二进制 | 保留旧制品、依赖、私有配置及一致备份。停写后备份整个宿主或用 SQLite 一致备份，避免漏掉 WAL。新实例在候选宿主验证现有客户端 | 切回原二进制与配套工作区，重新核对有效授权。旧版只接原 v1 工作区，不直接降级打开新版目录 |
| 产品或绑定 | 新候选宿主完成六项审批、批次导入和回归后再改消费指向 | 恢复上一套已审批且兼容的完整产品、绑定及批次。逐包切换不提供整组原子保证 |
| 数据修订 | 新编号、当前 pin 作 parent，核对来源和计划，保留旧交付、依据与回执 | 失败仍查 status，确认活动批次。显式回退后取得新回执和匹配的旧依据，整窗重查 |

数据回退命令使用当前活动标识 CURRENT_PIN 和已核验旧编号 OLD_BATCH。先查看 history，确认旧制品与当前授权仍有效。ROLLBACK_ACK 须为新路径。回退成功后用旧批次的交付目录及新回执执行 batch-receipt，更新工作台参数并重启。

```sh
"$PY" -m dpr.cli.batches --home "$HOST" history
"$PY" -m dpr.cli.batches --home "$HOST" rollback "$OLD_BATCH" "$CURRENT_PIN" > "$ROLLBACK_ACK"
```

## 5. 故障排查

| 信号 | 处理 |
|---|---|
| 采集不完整或两路冲突 | QP 核对权限、频率、日期、成员、成交与因子。保留上次成功批次及日期，停止新交付。不将缺行推断成停牌 |
| BATCH_CONFLICT / STALE_PARENT | DP 核对历史和当前 pin。隔离同号异内容交付，合法修订重新编号并关联当前发布 |
| 401 / 403 | 查身份有效性、角色、具名域和范围。禁止借用旧身份或从本机补数。恢复授权后重新对照 |
| 404 / INVALID_RESPONSE | 查是否混用 v1、v2 和宿主，核对产品版本、制品、字段与 HTTP 状态。禁止静默降级 |
| 409 NOT_READY / RELEASE_CHANGED | 前者查就绪条件与日期覆盖，后者清空整轮并核对新回执。必要时换对应依据并重启 |
| 422 CHECK_FAILED / OUTPUT_INVALID | 查逐日应到数、缺行、重复、字段类型与产品规则。修复源或制品后重新审核，失败不输出业务数字 |
| 503 / 504、连接失败 | 查目标实例、回环地址、服务日志和源读取时限。恢复后重查完整窗口，确认新追踪号 |
| 同批但结果不同 | 保留回执、日期、差异项、版本和追踪号。核对复权、分母与源修订，不将差异项直接用于正式结论 |

内部排查以应用运行时间、host、批次、generation、pin、产品版本及已有 trace_id 关联。DP 端可用 `"$DP" --home "$HOST" trace "$TRACE_ID"` 复查单次执行。失败响应缺追踪号时按时间和发布历史定位。日志与工单不附凭据、原始行情、名单或文稿。
