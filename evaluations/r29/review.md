# R29 双副本回归与盲评

[阶段结果](../../docs/phase-acceptance-r29.md)　·　[样本和评分线](cases.json)　·　[脚本逐项记录](scripted.md)

## 运行边界

仅在登记的 round-29 开发副本根目录执行。两副本各自已安装带 MCP 的虚拟环境。先按研发计划隔离环境，保留原 uv 缓存和解释器位置。使用开发副本的本机测试镜像摘要。以下例子用未占用的批号。不要在正式目录执行。

```sh
export UV_PYTHON_INSTALL_DIR="$(uv python dir)" UV_CACHE_DIR="$(uv cache dir)"
mkdir -p var/home var/tmp var/dsh
unset TUSHARE_TOKEN TUSHARE_PRO_TOKEN OPENAI_API_KEY DEEPSEEK_API_KEY
export HOME="$PWD/var/home" TMPDIR="$PWD/var/tmp" DSH_HOME="$PWD/var/dsh"
export PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring PATH="$PWD/.venv/bin:$PATH"
export QUANTPACT_TEST_IMAGE="$(cat var/research-image)"
python -m pytest -q tests/test_r29_acceptance.py
python evaluations/r29/run.py --suite normal --run check01
python evaluations/r29/run.py --suite faults --run check01
python evaluations/r29/score.py --run check01
sh evaluations/r29/regress.sh
```

评测目录为 `var/r29-eval/<批号>/<script或local>/<normal或faults>/<编号>/`。每次先独占建立目录。续跑前先检查同组的清单、编号、模型、已发布的输入摘要和已通过的预览摘要。已有目录不覆盖，选中旧失败或未完成样本时退出状态也为失败。可重复指定 `--id V1 --id V2`。进程中断未产出 result.json 时记为缺失，计分时按超时。不得删除旧目录补跑，修复后用新批号重跑整组。result.json 只留状态、时长、模型标识、反馈类别、调用、用量、核对字段和摘要。实际账本、图文和审稿只在临时目录。preview.html 含内嵌图和演练标识。脚本替身只用于协议回归，其审稿回执预设无异议，篇幅提示仍保留。

回归前、中、后核对双方工作树干净且提交未移动。按对照、开发顺序执行。每侧只使用自己的解释器、HOME、DSH_HOME 和临时目录，uv 离线。两边均加载同一本机 DSH CLI，使用同一测试镜像。命令退出码、测试计数、提交与环境在各自 `var/r16-<UTC时间>/summary.json`，另存命令日志和错误输出。跳过、命令失败、测试无通过记录均不能通过。工具目录比较完整十一工具模式和四技能名。两个副本均从固定基线提交提取同一份 compare_r28 的 candidate 查询路径，记录比较器摘要，按 5,000 只 × 24 期对比全部 JSON 叶子。项目依次含概览、金额、逐期上涨比例、均线、成交、板块和留题。开发侧 comparison.json 汇总，changes.json 每行结构为记录下标和字段路径、对照值、开发值。工作台通过本机 ASGI 测试访问，实际保存和校验预览、导出一致性。另测开发侧插件 UI 和 daily 构建。通用套件与上述图文、故障、量表独立运行，便于保留各自首轮。

## 正向样例与核算

固定 24 个合成工作日观测，最后一期为周五 2025-04-18。未使用真实日历。周六期和周日期由合成闭市记录确认。每期十只，常规收盘与参考均为 100，成交各 10 亿元。last 按时间列出末几期前若干只收盘为 101 的只数。new 在末期替换尾部成员，extra 在替换者中另计上涨家数。cash 是末期前若干只的成交增量，单位亿元。板块模式依次取沪主板四只、创业板三只、科创板三只，returns 给出末期个股涨幅百分数。板块组前一期沪主板等权为 1%，其余为零，保留可比变化。

- V4 逐日上涨从 4/10 到 6/10，共同名单从 4/7 到 3/7，不能只看总数。T1 净增 8 亿元，同向并列的两笔各 5 亿元都要剔除，剩余为负 2 亿元。
- M2 均线只计有历史的六只，其中两只站上。上涨占比另计新来的四只，为 6/10。B2 各组涨幅合计分别为 8、6、6，均值同为 2%，板内上涨比例分别为 1/4、3/3、2/3。
- S1 中间恰好一半打断连续记录，末尾连续两期。严格过半有三期，只有两期可看后续。W1 截至周五连续三期，周六不加一期。E1 有完整历史的五只中三只站上，按当期名单则只有三成上涨。

通过正式发布函数在本机合成目录内写入，使用模拟权限，不授予账号操作权。控制器走 live 权限分支，替换事件时钟与输出的演练标识。固定题只能在实际排名前三中改顺序，未入围即失败。AUTO 不干预排名，单列。脚本与本机模型各需一个完整通过且无关键错误的 AUTO，缺失、失败或关键错误单独阻断整组通过，不改变固定二十例分母和排序。预期值只用于核验，不进提示词。主算、独立核算、绑定后再对照手算字段。通过需 ready 及预览回读完整，四幅不同的 PNG 与核验文件一致。脚本通过不代表语义、推荐篇幅或阅读质量通过。研究预留与复跑不符使用受控执行器替身。F7 在派工后注入超时回执。F10 只用本机模拟账号，并验证重启后仍仅一次建稿。

## 仅在明确获准后运行本机模型

由操作者先在本机核对指定已安装模型与服务版本，不下载，不枚举个人模型库，不接入个人 DSH 配置。把核实后的七项字段单独保存到新文件 `var/engine16.json`。可从本轮已核对的同机结果的 engine 字段恢复，先确认安装和版本未变化。示例如下，变更机器或版本须重新核实并开新批。运行器会比对响应中的模型名，摘要、量化与宿主版本来自操作者记录，运行器不查询其他端点。

```json
{"engine":"ollama","version":"0.40.25","model":"qwen3.8:27b","digest":"22130167c4c20e20c7b71454612966ca8e8171e9b3cc8ab6ce8aa6cbfec79643","quantization":"Q4_K_M","system":"26.5","machine":"arm64"}
```

```sh
python evaluations/r29/run.py --suite normal --local-model --run local01
python evaluations/r29/score.py --run check01 --local-run local01
```

固定 HTTP 回环 `127.0.0.1:11434/v1/chat/completions`，禁代理和重定向，单请求超时设为 240 秒。每次单消息、无工具或图片，使用 daily_host.dispatch 的真实提示词和独立审校上下文，最多两次定向修复。调用是 Python 本机适配器，未测桌面交互。host_calls 为适配器调用数，model_tools 为模型工具调用数。用量未返回时保留缺失。成功计时从合成发布完成到取回预览，失败保留实际耗时并在 P90 排序中按无穷大计。20 取第 18 项，超时在该位置显示 null。至少 18 篇、P90 不超过 900 秒、无关键错误且十项故障都符合才达到相应技术门槛。程序无法自行判断事实含义、作者体验、实机审核和真实渠道。计分命令只要任一组或作者评阅未通过就非零退出。

## 十对盲评

预先选定 V1、V4、T1、T2、M1、M2、B1、S1、W1、E1。只采用本机模型通过核验的实际成稿。不拿脚本稿填补。请由评测组织者准备同批 R28 稿，没有时准备等事实人工稿。自行核对匿名、同批、事实与图片，使用可信的离线单文件，保留「合成演练」。在本机模型批号目录下放 `references/V1.html` 和 `references/V1.json` 等。后者格式为 `{"source":"r28","batch":"同批结果的完整摘要","same_facts":true}`，人工稿用 human。程序只能检查标记、元数据和摘要，不能判断人工稿是否等事实。缺稿保持待验。

待稿件备齐后执行一次 `python evaluations/r29/score.py --run check01 --local-run local01 --prepare-review`。随机打乱十对和每对左右顺序，所有基准稿和元数据须成对，拒绝与候选完全相同的摘要。先校验，再整体写入 review 目录。校验或写入失败后可以重试。对应关系保存在 review/key.json。只让作者看 review/blind 子目录。缺任一侧会标 available 为 false。表单 forms.json 按 A、B 两稿分别填写。评分前不要向作者展示结果目录、版本映射或程序评级。评分后去掉准备参数重跑，按来源单列。首次表单和原稿不可覆盖。

| 字段 | 填写方法 |
|---|---|
| percent | 顺序为事实与口径、选题价值、反例与解释、语言与结构、图文体验，权重 30、20、20、15、15。缺失填 0，重写填 50，小改填 80，直接采用填 100 |
| critical | 关键数值、方向、日期、分母、单位、图文、批次、泄密、权限或重复建稿任一错误填 true，否则填 false |
| delete、figure | 最想删的一段和最有用的一张图，可填「无」。只在本机保留 |

十对均完成、候选至少八篇达到 85 分、没有低于 75 分及关键错误才通过。作者未评时留空，不能把缺失当成作者打零分。模型评分、模板回执、模拟账号和真实微信核对分别记录。
