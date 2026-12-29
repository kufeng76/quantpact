# 参与 QuantPact

从 [main](https://github.com/kufeng76/quantpact) 创建分支。每份拉取请求解决一个可验证的问题，描述用户可见变化、兼容性和验证结果。修复缺陷先准备可在公开仓库运行的合成反例，并覆盖不应被拦截的正常情况。提交遵循 [Apache-2.0](LICENSE)。

## 快速验证

使用完整 Git 克隆、uv、Python 3.13 及 Node.js 24。首次同步会下载锁定依赖。安装 Python 3.11 的用户也可运行基础发行包检查。

```sh
uv sync --locked --python 3.13 --extra mcp
uv pip check
uvx ruff@0.17.8 check
uv run --locked --extra mcp python -m pytest -q tests/test_public_regressions.py tests/test_r25.py
node --test tests/*.test.mjs plugins/deepseek-harness/quantpact/ui/*.test.mjs
git diff --check
```

仅文档修改也要确认链接、示例和命令仍有效。提交前检查 `git diff --cached`，避免包含个人路径、真实稿件、行情授权、凭据、宿主会话和渲染过的本机插件。安全问题请按[安全报告说明](SECURITY.md)私密提交。

## 完整回归和交付变更

按[质量保障指南](docs/quality-r30.md)隔离用户目录。下列命令适合完整克隆，普通贡献无需安装 DeepSeek Harness 或使用真实账户。

```sh
uv run --locked --extra mcp python -m pytest -q -rs tests
```

交付工具从已提交的 HEAD 打包。升级测试读取首个开源版本的提交，浅克隆缺少基线时会明确跳过。可执行 `git fetch origin tag r29` 补齐，然后重跑 `tests/test_r29_delivery.py`。真实 Docker 和宿主测试需要额外环境，提交时列出跳过项。数据格式有变化时，说明旧稿、旧权限和降级的处理方式。

## 维护者流程

试运发现的问题按[试运与版本流程](docs/product-trial.md)关联[摩擦编号](docs/friction-ledger.md)、需求、同题对照结果与交付版本。发布后回到同类真实场景复验。公开材料只收脱敏结论与合成反例。

本机维护者从同步后的 main 执行[独立副本流程](AGENTS.md)，开发和对照环境互相隔离。旧实验轮次保持冻结，私有历史、原始试验数据和旧分支不得整体并入公开历史。需要复用的行为先用合成材料说明，再按模块重新评审。合入前检查测试、构建、升级、回退和文档。通过后快进合入，核对自动清理输出并同步 main。

主线同步、GitHub Release、Python 包分发和本机安装分别记录。正式交付必须按[双插件规范](docs/dsh-pair.md)统一发布、验收与回退工作台和两个插件。插件源码包须覆盖两套入口，禁止仅测日稿。不得覆盖已发布的标签和附件。新增版本须在 [CHANGELOG](CHANGELOG.md) 说明适用范围和迁移要求。
