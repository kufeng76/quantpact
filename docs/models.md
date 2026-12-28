# 投研助手模型配置

## 在工作台设置

从右上角进入[模型配置](http://127.0.0.1:8788/models)，无需先下载行情。

1. 选择 Ollama，可从「选择已安装模型」中选取完整标签。安装新模型后点「刷新本机列表」。
2. 使用云端时，选择 DeepSeek、通义千问 · 百炼或 OpenAI，填写模型 ID（例如 `deepseek-flash`，无须供应商前缀）和 API Key。勾选允许发送问题的选项后才能测试或启用云端。
3. 「测试连接」用固定示例检查推理和结构化结果，不保存输入、不改变当前模型。云端测试可能计费。检查失败时请核对本机 Ollama 服务，或云端模型权限、API Key 和余额。
4. 「保存并启用」立即切换当前工作台的后续提问。返回工作台前可在页面底部核对模型。其他标签页提示配置变化时请刷新。

模型名和选择记录保存在当前账户的 `~/.config/quantpact/models/settings.json`。API Key 按供应商单独保存在系统凭据库（macOS 钥匙串），不进入该文件。密钥框留空时优先使用已保存的密钥，否则使用对应环境变量。「删除已存密钥」仅删除钥匙串里的条目，环境变量仍可能有效。凭据库不可用时，仍可用环境变量配置，不会降级为明文存储。

启动时 `QUANTPACT_OFFLINE=1` 优先，禁用测试和保存。显式指定 `QUANTPACT_LLM_CONFIG` 时，工作台启动使用 YAML 选中的模型，页面切换仅对该次运行生效，密钥仍可保存。

### 用 YAML 指定启动模型

首次启动未指定配置时，默认访问本机 Ollama 的 `http://127.0.0.1:11434`，模型为 `qwen3.8:27b`。请先确认服务已启动，且 `ollama list` 中有该标签。程序不会安装、下载模型或自动切换服务。

1. 在项目根目录运行以下命令，把[示例配置](../examples/llm.yaml)复制到本机工作目录，并为当前终端指定路径。

   ```sh
   mkdir -p var
   cp -n examples/llm.yaml var/llm.yaml
   export QUANTPACT_LLM_CONFIG="$PWD/var/llm.yaml"
   ```

2. 编辑 `var/llm.yaml`。使用其他本地模型时，保留 `default: local` 和 `allow_cloud: false`，把 `models.local.model` 改成 `ollama_chat/` 加本机完整模型标签。只支持本机 Ollama 地址。
3. 使用云端时，选择下表中的配置名，把 `llm.default` 改为该名称，同时设置 `allow_cloud: true`。在启动进程的环境中提供对应密钥。YAML 的 `api_key_env` 只写变量名，不要写入密钥值。示例模型可以换成同一供应商下支持 JSON 对象输出的聊天模型。

   | 配置名 | 示例模型 | 密钥环境变量 |
   |---|---|---|
   | `deepseek` | `deepseek/deepseek-flash` | `DEEPSEEK_API_KEY` |
   | `qwen` | `dashscope/qwen-plus` | `DASHSCOPE_API_KEY` |
   | `openai` | `openai/gpt-4o-mini` | `OPENAI_API_KEY` |

4. 重新启动 `uv run --locked quantpact quotes`，刷新页面，在提问前核对显示的模型。云端状态只反映配置，不会自动测试。测试或提问才会发起推理并可能产生费用。要恢复工作台保存的偏好，执行 `unset QUANTPACT_LLM_CONFIG` 后重启。要切回本机，可在页面选择 Ollama 并保存。

## 问题和数据范围

快捷问题由本机计算。自由提问优先匹配本机规则，必要时请求所选模型识别问题类型。启用云模型时，问题文本可能发给供应商，请避免填入凭据或持仓。模型不可用时，可继续使用快捷问题。使用 `QUANTPACT_OFFLINE=1` 启动可禁用推理。
