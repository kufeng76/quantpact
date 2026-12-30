# QuantPact · A 股投研

在对话中请求“用 QuantPact 复盘最近一期沪深市场，核对样本、上涨面和成交变化”。先看可用日期和修订状态。没有行情时请到工作台检查更新。

六个只读工具提供行情状态、市场概览、市场宽度、成交结构、交易板块和历史留题。插件不会更新行情、修改稿件或发布内容。结果是实际返回样本的统计，不能据此断言全市场完整或推断停牌。

请求“用 exploratory-research 研究最近 20 期放量且上涨占比下降的日期与下一期表现”。describe_dataset 查询字段和当前授权。prepare_dataset 创建私有快照。run_research 消耗授权预算并保存每次代码与结果。使用者需先在本机准备固定镜像并开启研究。每次研究最多 10 次，累计 300 秒，单次最多 60 秒。逐股计算另需授权，结果只留在本地。

工具结果会进入当前模型的上下文。使用前核对模型、数据授权和留题隐私。插件本身不限制宿主其他工具。请保留安装目录和 Python 环境，移动后重新构建并安装。

Read-only reviews and optional sandboxed research over local snapshots. Confirm the selected model is allowed to receive the aggregates before invoking tools.

用 research-audit 检查指定尝试的证据和反例。verify_research 选择复跑时消耗同一授权的额度。research-report 通过 generate_research_report 生成本机私人报告。公众号初稿需要本机另行授权和独立核算，仅供作者人工审校。插件无发布工具。

在独立的汇总研究授权内发送「选题」查看市场线索和候选，发送「接续选题」找回同一授权下的问题。「验证选题 Q1」会消耗当前预算执行实验和复跑，请核对题号。计划不跨授权读取，不接收个人原始反馈，不会生成日稿或自动发表。
