# R29-02 合成样刊与能力记录

2026-12-25，macOS，桌面安装包 0.3.0-rc.5。可直接打开[合成样刊](sample/article.html)，或从样刊目录查看[会话原文](sample/article.md)和[PNG 原图](sample/chart.png)。两个分组各 20 只，均为虚构。图中数值、图注及正文与图形一起离线保留。

| 项目 | 实测结论 | 证据边界 |
|---|---|---|
| desktop_version | passed | 安装包 Info.plist 的 CFBundleShortVersionString 为 0.3.0-rc.5。|
| inline_preview | unverified | Node 已逐字节比对原生消息适配器输出和样刊 Markdown，Pillow 已解码检查本地图。没有隔离 Electron 窗口观察。|
| trusted_action | unverified | 宿主有注册动作与卡片回调的接口。本次没有观察真人点击回调，日常包未注册写操作。|
| resume_event | unverified | headless 可移除包后重启。当前没有断网重开 Electron 后恢复同一任务的事件回执。|
| draft_access | unverified | 已查官方协议，没有授权账号读回草稿的回执。|

## 宿主与构建链

| 层 | 已核对版本或接口 | 适用范围 |
|---|---|---|
| 安装包 | DSH 0.3.0-rc.5；runtime/versions.json 列 Node 24.22.3、pnpm 11.28.5 | Electron 独占 desktop profile；其 CLI 在 desktop 模式拒绝 --dump-default-config。不能从这个错误推断 UI 渲染失败。 |
| CLI + Cordis | R29-01 在独立 HOME 做过 R28 安装、卸载和重启；legacy 模板保留 MCP stdio、技能和验收预设 | 合成调用看见四个技能、十一项 QuantPact 工具。daily 包空注册；还需在实际日常会话检查模型可见工具和权限。 |
| 浏览器 | dsh-client-ui-chat 的 ChatView 支持 conversation.chat.markdown.fence，也支持消息完成后独立段落的 Markdown 图片；dsh-client-ui-sidebar-documentpreview 提供静态 HTML 侧栏预览 | 本样刊采用原生相对图路径，以样刊目录为会话工作目录。原生消息适配器只选固定版本，由宿主供给该版原文，Node 25.6.1 可直接加载 TypeScript。尚未注册到桌面。 |
| 卡片 | dsh-action-cards 的 ctx.actionCards.register 校验 schema、verbs 和 handler；dsh-client-ui-action-cards 的卡身取得绑定的 act | 卡片提议、聊天确认、通用 user-approval 均不足以证明真人操作。日后由独立 handler 核验账号、版本、权限和重复点击。 |
| 图像回传 | dsh-mcp-client 可以将图片带入模型上下文 | 本样刊从本机预览 PNG；未给模型提供图片工具或确认工具。 |

接口证据来自安装包所附同版本的上述组件 README。构建样刊使用项目 Python 环境和 Pillow 的既有财经图表渲染器。图源显式标为合成；测试覆盖出版图默认渲染。运行下列命令可从开发仓库生成另一份样刊和当前机器的能力报告。

```sh
python -m tools.probe_r29 var/dsh --sample var/sample-v1
python -m pytest -q tests/test_r29_probe.py
```

## 实机补验

1. 在独立 macOS 测试用户或一次性 VM 中启动相同版本 Electron，选择仅含合成输入的本地会话。保持网络仅通回环模拟提供方，把工作目录设为生成的 sample-v1。当前操作环境没有建立独立的桌面登录会话。
2. 让回环脚本提供方把 article.md 原文作为助手完成消息返回；检查标题、全文、图注、图像顺序和图片放大，并保存不含个人信息的观察编号。若自定义渲染未出现，使用同一原生消息检查相对路径；若只在 HTML 侧栏可见，记录内嵌失败。纯文本或文件链接不能替代图片观察。
3. 后续安装具备卡片 handler 的包后，用假连接器检查只展示、聊天说“确认”、旧版本和重复点击。只有绑定当前版本的实际点击可触发一次模拟回调。关闭外部网络，退出并重开同一 Electron 会话，检查原图及任务是否可见、事件是否续做且执行次数唯一。单纯看到历史消息不足以通过恢复验收。
4. 操作者可将脱敏观察摘要放入隔离 profile 的 operator-receipts.json。每项键取上表能力名；记录 source 为 operator，event 依次取 desktop_inline_sample、desktop_bound_action_callback、desktop_offline_reopen_callback、authorized_account_draft_readback，result 为 passed 或 failed，evidence 写实测日期、动作、结果和可核对的记录编号。仅安装、模拟账号、超时或事件不匹配保留 unverified。这个文件只整理人工观察，不用于开通接口或授权。

## 微信渠道

研发期间使用本地假端点。账号是否有相应接口权限、可用调用次数、永久素材余量、出口 IP 白名单及凭据有效性要由授权账号逐项核对。access_token 由独立连接器在运行时使用；样刊、研究容器、模型和能力文件均不需要凭据。

- 封面先创建图片永久素材，草稿引用返回的 thumb_media_id。正文图用 multipart media 上传 JPG/PNG，官方上限为小于 1 MB，正文引用返回的 URL。[永久素材](https://developers.weixin.qq.com/doc/service/api/material/permanent/api_addmaterial.html) · [正文图片](https://developers.weixin.qq.com/doc/service/api/material/permanent/api_uploadimage.html)
- draft/add 接收 articles，单篇 news 标题最多 32 字、作者 16 字、摘要 120 字，正文小于 2 万字符及 1 MB。获准实测后以 media_id 调 draft/get 对照同一版本的标题、正文、封面及内图。缺少回执转待核对。当前没有执行任何真实写入。[添加草稿](https://developers.weixin.qq.com/doc/service/api/draftbox/draftmanage/api_draft_add.html) · [读取草稿](https://developers.weixin.qq.com/doc/service/api/draftbox/draftmanage/api_getdraft.html)
