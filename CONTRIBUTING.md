# 参与 QuantPact

以 [main](https://github.com/kufeng76/quantpact) 为起点。问题报告请写明系统、版本、最小复现步骤、实际结果和预期结果。使用合成数据，提交前检查截图、日志和补丁中是否残留个人路径、凭据或真实稿件。涉及安全问题请看[安全说明](SECURITY.md)。

## 本机验证

使用 Git、uv、Python 3.13 和支持 TypeScript 类型剥离的 Node.js（建议 24 或更新版本）。macOS 是当前完整验收平台。维护者使用[独立副本流程](AGENTS.md)，每轮环境和临时数据留在副本内。

```sh
uv sync --locked --extra mcp
uv run --locked --extra mcp python -m pytest -q -rs
node --test tests/*.test.mjs plugins/deepseek-harness/quantpact/ui/*.test.mjs
git diff --check
```

首次运行需要下载锁定依赖。离线安装测试还需要已缓存的 Python 3.13 和构建依赖。可按[插件交付说明](docs/delivery-r29.md)设置独立 HOME 和 DSH_HOME。Docker 研究执行测试需先运行 `sh tools/build_research_image.sh`，再将 `QUANTPACT_TEST_IMAGE` 设为 `var/research-image` 中的镜像 ID。未配置可选环境时，请在提交说明中列出跳过项。公开仓库没有早期私有版本，交付测试会自动执行重装和回退演练。

## 提交变更

从 main 建分支，每个拉取请求解决一个明确问题。说明行为变化、兼容性、复现与验证结果。修复缺陷时尽量附上回归测试。数据格式有变更时请说明迁移及回退方式。不要提交运行环境、真实数据、模型授权或打包后的本机插件。贡献遵循项目的 [Apache-2.0 许可证](LICENSE)。
