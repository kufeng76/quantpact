# QuantPact · A 股日频研究与财经创作

**[R32 · 自主研究与每日选题会](docs/r32.md)** · [English](README.en.md) · [质量保障与回退](docs/quality-r30.md) · [更新记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md) · [R25 部署与恢复](docs/baseline-r25.md)

[![Quality](https://github.com/kufeng76/quantpact/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/kufeng76/quantpact/actions/workflows/quality.yml)

面向个人研究者，在同一份收盘行情上查看市场变化、追问指标、管理自选股并编辑图文、核对数据并分别导出读者稿与私人审校资料。

R32 增加研究规划、隔离实验、独立复核和成果转交。打开「公众号创作」里的每日选题会，查看问题、发现和反证，再决定写、追、存或弃。编辑保留最终决定权。真实研究仍限 24 期，长期实验仅供合成演练。[验收与限制](docs/r32-h.md)

[创作指南](docs/studio.md) · [R29 基线](docs/baseline-r29.md)

[每日创作试运与版本流程](docs/product-trial.md) · [产品摩擦账本](docs/friction-ledger.md)

## 自主研究与每日图文 · 人工终审版

在 DeepSeek Harness 桌面端新建「QuantPact 每日图文」会话，发送「今天的稿子」。先用默认的合成演练熟悉选题、研究、配图和改稿。演练数据为虚构行情，不能用于发表。正式材料需要作者逐项核实数据许可和模型授权，成稿由作者终审。新建「QuantPact 自主研究」会话可发送「复盘」。两个入口[同版安装、验收和回退](docs/dsh-pair.md)，权限分别管理。全自动成稿尚未达到 18/20，未开放自动发表。

[每日图文使用指南](docs/daily-r29.md) · [重建、试用与回退](docs/delivery-r29.md) · [实测结果](docs/phase-acceptance-r29.md)

## 在本机启动

使用 Python 3.11+、uv 和当前仓库。首次在仓库根目录运行以下命令。

```sh
uv sync --locked
uv run --locked quantpact quotes
```

打开[市场概览](http://127.0.0.1:8788/)。已安装的 Mac 也可以双击 [启动工作台.command](tools/启动工作台.command)。升级前请先保存手头的文字，重启服务后刷新旧标签页。

1. 首次接入真实行情时，在交互终端运行 `uv run --locked quantpact configure-tushare`，按提示输入自己的 Tushare Pro 凭据。已有配置继续使用。打开工作台点「更新市场」。
2. 在[数据中心](http://127.0.0.1:8788/#data)检查目标日期、实际日期、覆盖范围与缺失字段。日线只统计实际返回的合格沪深 A 股样本。不能根据缺行判断停牌。市场概览使用未复权 MA20。
3. 在[市场研究](http://127.0.0.1:8788/#study)核对指标，到[投研助手](http://127.0.0.1:8788/#assistant)提问，再到[公众号创作](http://127.0.0.1:8788/#write)预览、审校、导出。对外使用前自行核实传播授权。
4. 在[我的自选](http://127.0.0.1:8788/?pool=watch)管理股票名单。macOS 首次配置收盘任务可执行 `uv run --locked quantpact quotes-schedule`。已安装的任务无需重装。市场与自选开关相互独立。

[模型配置](http://127.0.0.1:8788/models)支持本机 Ollama 和主动选择的云端服务。快捷问题可在本机完成。云端自由提问可能发送问题文本，请避免输入私人信息。详见[研究手册](docs/research.md)、[自选股](docs/watchlist.md)与[模型说明](docs/models.md)。

## 离线复验

以下命令使用仓库内的合成数据，不需要行情或模型凭据。前两条检查七表输入并计算日频指标。第三条模拟分页取数与因子修订。

```sh
uv run --locked quantpact ingest examples/daily
uv run --locked quantpact daily --day 2026-12-16 --out var/releases
uv run --locked quantpact tushare-demo
uv run --locked --extra mcp python -m pytest -q -rs tests
```

`quotes-update --json` 执行真实调度判断，在到期时会联网。只看状态请使用数据中心。完整命令列表见 `quantpact --help`。退役入口及历史版本见[升级说明](docs/baseline-r25.md)。

[产品定位](docs/PRODUCT_STRATEGY.md) · [近期研发](docs/roadmap.md) · [交付记录](docs/STATUS.md) · [本机开发](AGENTS.md)

## 开源许可

本项目采用 [Apache-2.0](LICENSE)。示例使用合成数据。行情、第三方服务和模型须另行取得相应授权。发现安全问题请[私密报告](SECURITY.md)。
