# QuantPact · Daily A-share research and writing

**[R32 · Research planning and the daily editorial meeting](docs/r32.md)** · [中文](README.md) · [Checks and rollback](docs/quality-r30.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [R25 deployment and recovery](docs/baseline-r25.md)

[![Quality](https://github.com/kufeng76/quantpact/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/kufeng76/quantpact/actions/workflows/quality.yml)

Review daily Shanghai and Shenzhen equity observations, investigate market breadth, manage a personal watchlist and prepare a private article with supporting evidence. The application runs on your Mac with Python 3.11+ and uv.

R32 adds research planning, isolated experiments, independent checks and a handoff to the daily editorial meeting. Review the evidence and counterexamples before drafting, following up, saving or dropping a story. Live research remains limited to 24 observations. Long-history examples use synthetic data. [Evaluation and limitations](docs/r32-h.md)

[Writing guide](docs/studio.md) · [R29 baseline](docs/baseline-r29.md)

## Research and daily articles with final author review

The two [DeepSeek Harness plugins](docs/dsh-pair.md) use one installed release with separate tools and permissions. Upgrade, verify and roll them back together. Open “QuantPact 自主研究” for research.

Open “QuantPact 每日图文” in DeepSeek Harness and send “今天的稿子”. Rehearsal uses synthetic prices and must stay private. Live work requires separate data and model permissions. Review every draft before use. The unattended 18/20 target remains open. See the [author guide](docs/daily-r29.md) and [acceptance record](docs/phase-acceptance-r29.md).

## Start the workspace

```sh
uv sync --locked
uv run --locked quantpact quotes
```

Open the [workspace](http://127.0.0.1:8788/). For a new installation, use `uv run --locked quantpact configure-tushare` in an interactive terminal to configure your own Tushare Pro access. Select 更新市场 for the first live collection. Keep existing credentials and scheduled jobs when upgrading.

- Check dates and coverage in the [data center](http://127.0.0.1:8788/#data). The market view uses eligible daily rows received from the provider and unadjusted closes for MA20. Missing rows cannot establish suspension status.
- Use the [research assistant](http://127.0.0.1:8788/#assistant) and [writing workspace](http://127.0.0.1:8788/#write) to prepare a draft. Verify publication rights separately. Presets work locally. [Model settings](http://127.0.0.1:8788/models) offer Ollama and optional cloud providers. Free text can reach a selected cloud provider.
- Manage the [watchlist](http://127.0.0.1:8788/?pool=watch) separately. On macOS, `uv run --locked quantpact quotes-schedule` installs the user job once. Market and watchlist updates have independent switches. The scheduled command `quantpact quotes-update --json` can contact providers when due.

## Offline checks

```sh
uv run --locked quantpact ingest examples/daily
uv run --locked quantpact daily --day 2026-12-16 --out var/releases
uv run --locked quantpact tushare-demo
uv run --locked --extra mcp python -m pytest -q -rs tests
```

These examples use synthetic inputs. The former protocol and rehearsal commands have been retired. Use `quantpact --help` for supported commands and [the upgrade notes](docs/baseline-r25.md) for the migration list.

## License

[Apache-2.0](LICENSE). Market data, third-party services and models require separate permissions. Examples use synthetic data. [Security reports](SECURITY.md)
