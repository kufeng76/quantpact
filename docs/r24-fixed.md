# R24 真实固定股票池的历史对照

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

> 本轮已验收合入，临时副本与数据已清理。下文为当轮记录。重新部署请从[运维手册](services-operations.md)开始，当前适用范围见[联合验收报告](phase-acceptance-r21-r24.md)。

2026-12-24 · 本机独立开发验收。R23 已快进合入 QuantPact f874359 和 DatumPact c0f4709。R24 使用 QuantPact 0.1.0b2.dev24 与单独构建的 DatumPact Runtime 0.2.0a2，数契开发提交 ed0d82d 只补充了复验记录。正式工作台仍在原进程运行。

## 可见范围

打开独立预览的「数据中心 → PILOT20 · 沪深固定池 · 真实历史」。选择交易日期可逐项查看本机复算、数契结果及差异。展开「查看 20 日对照明细」可按日期跳转，差异会并列显示。展开「查看本次依据」可看采集完成时间、版本、成员与输入摘要、发布标识及逐项追踪。页面重新进入和「重新对照」都会发起新的服务查询。停留期间显示上次核验时间，不自动联网采集。

- 范围沿用固定名单（历史路径 `src/quantpact/pilot.py`） PILOT20，沪深各 10 只。固定区间为 2026-10-23 至 2026-12-23。44 个开市日中前 24 日预热，2026-11-26 至 2026-12-23 的 20 个开市日逐项验证。
- 六项包括参与交易、上涨、下跌、平盘、具备 MA20 样本与站上 MA20。涨跌比较原始收盘价和参考昨收。复权收盘价等于原始收盘价乘当日有效后复权因子。MA20 包含当日，严格大于均值计入站上。零值必须有成功记录。
- 本轮只接受固定全员均有正成交证据的历史窗口，不外推沪深市场。未切换市场概览、问答、自选和稿件，未修改正式日线、试点指针、调度或备份。真实历史数据只在私有临时目录中使用，仓库记录方法、检查与结论。

## 来源与限制

[采集器](../src/quantpact/providers/fixed.py)将本机凭据只交给 Tushare Pro 原有 HTTPS 客户端。其他请求使用单独的无凭据客户端，禁用环境代理和跳转。只保存校验所需字段，不执行供应商返回的脚本。

1. 根据[上交所休市公告](https://www.sse.com.cn/disclosure/announcement/general/c/c_20260915_10832273.shtml)和[深交所休市安排](https://www.szse.cn/disclosure/notice/general/t20251222_618087.html)固定本窗口的开市日期。再核对[上证指数](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,day,2026-10-23,2026-12-23,62,)和[深证成指](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sz399001,day,2026-10-23,2026-12-23,62,)的逐日成交记录，两市须完整覆盖同一日历。该规则只适用于选定区间。
2. 从单独登记的 20 个代码和[上市资料](https://vip.stock.finance.sina.com.cn/corp/go.php/vISSUE_NewStock/stockid/600000.phtml)确定应到集合。全部要求上市日早于或等于首日。每只股票每天均须有 [Tushare 日线](https://tushare.pro/document/2?doc_id=27)及[腾讯行情](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600000,day,2026-10-23,2026-12-23,62,)记录，收盘价一致，成交量、成交额为正。第二路按整手显示，成交量容差半手。缺行、重复、跨日或冲突时整批停止。应到数来自名单，不能用实收行数填充。
3. 使用[新浪后复权因子](https://finance.sina.com.cn/realstock/company/sh600000/hfq.js)的生效日期序列，与独立上市资料核对起点。每根日线只使用当日或更早的生效值。相邻价格按旧因子除以新因子换算参考昨收，允许半分舍入差。因子不变时必须与前收完全相等。禁止以常数代替缺失因子。
4. 实测 Tushare 的 suspend_d 权限不足，trade_cal、stock_basic、adj_factor 与 daily_basic 受到频率限制。本次采用上述多源方案。逐日成交可以排除本窗口的全天无成交情况，未取得完整停复牌事件，无法判断盘中临停。没有真实停牌日的支持结论。若窗口、上市状态或产品范围变化，须重新核验依据与审批范围。
5. [本机复算](../src/quantpact/fixed_history.py)使用前向精确分数计算。快照侧按历史窗口逆向遍历，以十进制计算标志，再由独立数契服务执行六个已审查的 SQL 产品。两路共享归一化输入。数据来源交叉校验与算法复算是两项独立检查，后者无法发现全部上游遗漏。

## 复验记录

| 检查 | 本轮实测 |
|---|---|
| 日线、成交与上市 | 880 条日线、20 只上市记录、沪深各 44 个指数交易日均通过。与本机早期缓存重叠的 620 条日线收盘价及参考昨收均一致 |
| 复权 | 核验 4 次因子切换，均与对应参考昨收相符 |
| REST v2 | 20 个日期、120 项全部一致，重复执行的追踪号均更新。自第一笔请求开始固定发布回执，校验输入、成员、源修订、制品与快照 |
| 旧协议实验 | 在另一个一次性宿主用 REST v1 与 MCP 各复核 120 项，共 240 个不同追踪号。v1 与 MCP 仍无跨请求发布保证 |
| 拒绝与恢复 | 损坏本机依据、撤权、跨池、服务中断、回退后使用旧标识均整轮无数值。重启复查成功 |
| 工作台 | Chromium 1360 与 390 宽度，进入数据中心、零值、明细切换、依据、撤权清空和重新授权均通过。明细在两种宽度都能看全六列 |
| 回归 | R21 两仓独立安装与应用回退、R22 单项历史、R23 合成六项及切换压力复验通过。数契 275 项及 M1、M2 通过 |

## 独立复现

以下在 R24 的 QuantPact 副本执行。首次采集才需本机行情凭据及网络。读取凭据需符合项目原有权限检查。使用新的私有目录，不把凭据、快照、原始文件或追踪号提交到 Git。已完成本轮采集时直接执行第二段。

```sh
umask 077
.venv/bin/quantpact fixed-capture R24-A --out var/r24/capture
```

为两个 wheel 分别准备各自的 pylock.toml，见 [R21 独立构建](r21-services.md#从两个制品复验)。以下命令仅在当前目录存在一份 reference 文件时适用。多批次时明确指定所需文件。

```sh
umask 077
APP=var/r24/dist/quantpact-0.1.0b2.dev24-py3-none-any.whl
DPR=../datumpact/var/r24/dist/datumpact_runtime-0.2.0a2-py3-none-any.whl
mkdir -p var/r24/tmp
export TMPDIR="$PWD/var/r24/tmp"
.venv/bin/python tools/verify_fixed.py "$APP" "$DPR" var/r24/capture/reference-*.json --preview
```

预览命令仅在两个一次性环境中模拟审批，输出本机回环地址。回车关闭。去掉 --preview 可执行异常和恢复验证。默认服务环境不装数契。可选实验环境安装 lab 与同一数契 wheel 后，可执行 `var/r24/lab/bin/python tools/verify_fixed_protocols.py var/r24/capture/reference-*.json` 复核旧协议。

已有独立测试宿主时，按批次契约（历史路径 `datumpact/docs/batches.md`）登记 watch-pool 域、PILOT20、来源 pilot20-daily-qq-sina-v1、六项产品和经审核的 20 日计划。仅交付 outbox 下的批次，reference 文件留在应用侧。管理端完成试跑审批和发布，保留私有回执。应用侧通过 `quantpact batch-receipt` 复核回执，注入 QUANTPACT_DPR_TOKEN 后运行 `quantpact quotes --port 18788 --fixed-port 18765 --fixed-reference "$REF" --fixed-receipt "$ACK"`。回退或换批后需要匹配的新回执。移除三个固定池选项并重启即可回到本地模式。R23 的 --batch-port 仍为合成数据专用。

本次为个人本机隔离验证。临时批次随开发副本清理，不会自动进入正式数据区。后续接入需单独验证完整停复牌事件、范围变化、持续修订与当日收盘就绪条件。
