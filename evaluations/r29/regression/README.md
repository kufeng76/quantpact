# R29 历史失败稿回放

[旧协议失败集](failures.json)来自 15 批真实模型在合成行情下的 107 次执行。仅用于离线回归。未执行题不列入这里，冻结清单、计分分母和各批原成绩均保持不变。稿件含已知错误，不能作为行情或可发布内容。

```sh
python -IS evaluations/r29/regression/corpus.py
python -m pytest -q tests/test_r29_regression_corpus.py
```

第一条命令只需 Python 标准库和相邻的 JSON 文件，会逐批对账并重建各版文字。第二条用项目环境检查实际分句规则，以原题的合成输入重新计算证据，让现行一致性检查逐版检查全文。两条命令都不依赖历史任务目录、模型或网络。

| 批次 | 已执行 | 有私稿 | 成稿前阻断 | 通过 | 私稿送审版本 |
|---|---:|---:|---:|---:|---:|
| pilot01 | 21 | 7 | 14 | 0 | 7 |
| pilot02 | 21 | 6 | 15 | 0 | 6 |
| deep01 | 2 | 2 | 0 | 0 | 2 |
| deep02 | 2 | 2 | 0 | 0 | 3 |
| deep03 | 3 | 3 | 0 | 0 | 6 |
| deep04 | 3 | 3 | 0 | 0 | 5 |
| deep05 | 4 | 4 | 0 | 0 | 5 |
| deep06 | 5 | 3 | 1 | 1 | 4 |
| deep07 | 4 | 3 | 0 | 1 | 5 |
| evidence01 | 21 | 18 | 3 | 0 | 27 |
| evidence02 | 3 | 3 | 0 | 0 | 5 |
| density01 | 4 | 4 | 0 | 0 | 7 |
| review01 | 4 | 4 | 0 | 0 | 6 |
| timing01 | 6 | 4 | 0 | 2 | 7 |
| system01 | 4 | 3 | 1 | 0 | 5 |
| 合计 | 107 | 69 | 34 | 4 | 100 |

## 新版成稿回放

[arch01](arch01-failures.json) 单独保留两段解读、独立封面和本机推论。4 篇失败私稿共 5 版，每版保留全部 18 个读者字段。AUTO、V2、M3 首审超时，不推测这些稿件会得到什么评价。S1 有 5 条首审异议、5 处实际修订与 3 条复审异议。第二版保留异议，不作合格样本。

旧协议与 arch01 合计 16 批 111 次执行，73 篇私稿、105 个送审版本、455 条异议。另有 34 题成稿前阻断、4 题历史合格，仅记录状态及适用的拒因。不会把同一题在不同批次的结果混合计分。

```sh
python -m pytest -q tests/test_r29_regression_corpus.py tests/test_r29_historical_redraft.py tests/test_r29_archived_columns.py
```

旧协议用 system01/V2 的真实 10 条异议测试合并、配对和越权拒绝，9 处替换是合成测试数据。新版逐版以固定合成输入重新计算，核对完整原文、句序与重复对应位置，用实际修订还原下一版。保留每次审稿结论和未返回结论的区别。

## 审稿负担与去重回放

`python evaluations/r29/regression/review_load.py` 固定回放实测前的 105 版，逐版打印原材料与新格式字符数。配合 `python -m pytest -q tests/test_r29_review_load.py tests/test_r29_archived_columns.py` 可复核原文、证据、异议位置、实际修订及以下新增样本。

[load01](load01-failures.json) 增加 4 篇私稿、5 版全文、12 条异议、7 组配对。V2 的四个错误字段以 `invalid_fields` 标出，不作修订授权。S1 收到文字却缺少有效结论，记为 `absent`，保留与 arch01 超时的区别。M3 首审后实际修改四处，复审仍有一组重复。详见[验收记录](../../../docs/r29-review-load.md)。

三份合计 17 批、115 次执行。其中 77 篇私稿共 110 个送审版本、467 条异议、193 组配对。成稿前阻断 34 次，历史合格 4 次。新增样本独立核对，未改动原 105 版基准。

## 新研究稿

[实测前 110 版复盘](../../../docs/r29-study-history.md)用 `python evaluations/r29/regression/study.py` 离线复算。原文与新证据分别重建，新增事实不写回旧稿。

[study01](study01-failures.json) 单列 3 篇失败私稿 4 版、5 条异议、1 组重复配对，另记 1 次写作阻断。V1 未取得覆盖全稿的有效审稿结论，V2 首审超时。V3 的网络通道分类和适配器拒绝记录见[逐题结果](../study-results.json)。通过的两题不纳入失败稿。四份合计 18 批 121 次执行，80 篇失败私稿 114 版、472 条异议、194 组配对，另有 35 次成稿前阻断和 6 次通过。

用 `python -m pytest -q tests/test_r29_archived_studies.py tests/test_r29_study_history.py tests/test_daily_study_flow.py` 重建交叉研究、逐版编辑、异议和授权。原隔离任务齐备时，可用 `python evaluations/r29/regression/extract.py --study` 比对固定摘要。

## 双审与异常恢复

[dual01](dual01-failures.json) 有 3 篇失败私稿 4 个送审版本和 1 次写作拒绝。V2 两个版本共 11 条合并异议、2 组配对。AUTO 的事实核验和 S1 的编辑审读均缺有效任务标识，按没有完整结论处理。S1 另留 2 条独立事实异议，未并入完整双审统计。五份合计 19 批 125 次执行，83 篇失败私稿 118 版、483 条整稿异议、196 组配对，另有 36 次成稿前阻断和 6 次通过。

[逐题结果](../dual-results.json)保留阶段和失败分类。重提取用 `python evaluations/r29/regression/extract.py --dual`。无原始目录时可独立运行 `python -m pytest -q tests/test_r29_dual_archive.py`。

## 可靠性回放

[reliable01](reliable01-failures.json) 4 份失败私稿共 4 版，13 条异议和 6 组配对。六份合计 20 批 129 次执行，87 篇失败私稿 122 版、496 条整稿异议、202 组配对，另有 36 次成稿前阻断和 6 次通过。同稿实验重复使用历史版本，不增加送审原稿数。重提取用 `python evaluations/r29/regression/extract.py --reliable`。

`python evaluations/r29/regression/reliability.py` 保留本次实验前 118 版统计。执行 `python -m pytest -q tests/test_r29_reliability_corpus.py tests/test_r29_reliability_archive.py` 可分别核对原始 118 版、同稿审读和新增 4 版。

## 旧协议读法

- 批次下按原题号索引，含单列的 AUTO。34 题没有可回放私稿，分别为本地校验拒绝 24、无效提交 8、网络中断 2。只记终止原因和适用的本地反馈分类。通过题只记状态。
- `replay()` 按送审顺序给出每版的 `fields`，含标题、封面、备选题、摘要、段落、图题和图注。结尾追问在 `context` 最后一段。句序和异议编号从 1 起。31 次修订的 165 处替换按异议顺序存为 `edits`，空串表示删除。每次修改都以修前全文定位。
- 85 版有审稿结论，共 447 条异议。重复异议中 180 条有配对，34 组跨字段，另 63 条没有配对。保留同一句上的多条异议。pilot02 的 M2 有 17 条句序越界，在 `unlocated` 中单列，不猜测原句。另 15 版没有审稿结论，按 `missing` 区分超时 9、无效 1、空回执 5。
- **异议需另行核实。** system01 的 M3 把同一标题同时用于封面与正文，审稿标为重复。density01 的 V2 把总额差写成平均额差，M3 把历史不足写成无法站上。测试单独核对后两处事实错误和改后语句。局部修复不代表全文合格。

## 重提取

仅在 15 批原始隔离目录仍齐备时，从开发副本根目录运行 `python evaluations/r29/regression/extract.py`。脚本只读固定批次，核对合成批次、结果、任务检查点、异议引文、修后全文和最终预览。仅投影供读者查看的文本和必要的审稿位置、类别及替换文字。未成稿的工作文本、完整模型回复、图片、账户信息、任务标识和路径均不入集。重提取须与已固定摘要一致，已有文件只比对，不覆盖。原目录清理后，长期测试使用已入库的失败集。


仅重提 arch01 时运行 `python evaluations/r29/regression/extract.py --column`。它只读 arch01 的合成检查点和预览，核对账本与固定摘要，不读取用户的日稿。重提 load01 用 `python evaluations/r29/regression/extract.py --load`。提取器只用于复核原始目录，日常回归直接读取入库数据。

## 第四版裁定

`python evaluations/r29/regression/ruling.py` 独立统计送测前 122 版。运行 `python evaluations/r29/regression/ruling_replay.py` 从原始合成样本重新计算并逐版应用本批三次裁定和一次直接修订，对照 5 篇的 9 版全文。仅本机原始任务目录仍存在时可用 `--verify-local` 对账。合计 131 版，包括 M3 最终通过对照，不能称作 131 份失败稿。8 次同稿审读不另计版本。回归命令为 `python -m pytest -q tests/test_r29_ruling*.py`。

## 第五版核验

运行 `python evaluations/r29/regression/checked.py` 可离线复算送测前 131 版。运行 `python evaluations/r29/regression/ruling_replay.py --checked` 以合成样本重放 verdict01 新增的 10 版，保留原修订号。V1 的首次结构返修未形成送审稿。两份通过稿为对照。历史任务目录存在时可在末尾附加 `--verify-local` 对账。合计 141 版，诊断回执另存。专测可执行 `python -m pytest -q tests/test_r29_checked*.py`。

## 内容规划与版式

运行 `python evaluations/r29/regression/planning.py` 可复核送测前 141 版。运行 `python evaluations/r29/regression/planning_replay.py` 可重算 [plan01 的 10 个版本](plan01-versions.json)，逐版还原实际修订与读者文本。V2 第四版回执无效，S1 第一版缺编辑岗回执，保留事实岗记录，不补造合并结论。仅在原始合成任务目录仍存在时加入 `--verify-local` 核对检查点与脱敏档案。

## 审稿稳定性与受保护内容修订

运行 `python evaluations/r29/regression/stable.py` 复核冻结前 151 版。运行 `python evaluations/r29/regression/stable_replay.py` 复核 [stable01 新增 14 版](stable01-versions.json)，可在本地原始合成任务目录仍存在时附加 `--verify-local`。本批含 4 篇最终双岗无异议的对照和 3 篇未通过稿。运行 `python -m pytest -q tests/test_r29_stable*.py` 核对累计 165 版、阻断位置和独立同稿实验。
